"""Cloud library connection files and the private R2 book catalog."""
import base64
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
import uuid

from jmfolio.i18n import tr
from jmfolio.library.library_secret import LibrarySecret
from jmfolio.library.library_store import atomic

EXT = ".jmfolio-r2"
FORMAT = "JMFolio-R2/1"
BOOK = re.compile(r"JM[0-9]+")
HASH = re.compile(r"[a-f0-9]{64}")
TOKEN = re.compile(r"[a-f0-9]{32}")
CHUNK = 1024 * 1024
MAX_BOOK = 8 * CHUNK


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def credentials(values):
    fields = ("name", "endpoint", "bucket", "prefix", "access", "secret")
    if not isinstance(values, dict) or not all(isinstance(values.get(k), str) for k in fields):
        raise ValueError(tr("Invalid R2 connection file."))
    data = {k: values[k].strip() for k in fields}
    url = urlsplit(data["endpoint"])
    if (url.scheme != "https" or not re.fullmatch(r"[a-f0-9]{32}(?:\.(?:eu|fedramp))?\.r2\.cloudflarestorage\.com",
                                                    url.netloc) or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError(tr("Enter the HTTPS S3 endpoint shown in your Cloudflare R2 dashboard."))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", data["bucket"]):
        raise ValueError(tr("Invalid R2 bucket name."))
    if not all(data[k] for k in ("name", "access", "secret")):
        raise ValueError(tr("Enter a connection name and both access keys."))
    data["endpoint"] = data["endpoint"].rstrip("/")
    data["prefix"] = data["prefix"].strip("/")
    if "\\" in data["prefix"] or any(p in (".", "..") for p in data["prefix"].split("/")):
        raise ValueError(tr("Invalid folder prefix."))
    return data


def envelope(raw):
    if len(raw) > 32768:
        raise ValueError(tr("Invalid R2 connection file."))
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("name"), str):
        raise ValueError(tr("Invalid R2 connection file."))
    return data


def cipher(password, salt, nonce):
    from Crypto.Cipher import AES
    key = hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * CHUNK, dklen=32)
    return AES.new(key, AES.MODE_GCM, nonce=nonce)


def pack(values, password=""):
    data = credentials(values)
    out = {"format": FORMAT, "name": data["name"]}
    if password:
        salt, nonce = os.urandom(16), os.urandom(12)
        encrypted, tag = cipher(password, salt, nonce).encrypt_and_digest(encoded(data))
        out["sealed"] = base64.b64encode(salt + nonce + tag + encrypted).decode("ascii")
    else:
        out["connection"] = data
    return encoded(out)


def unpack(raw, password=""):
    out = envelope(raw)
    if "sealed" in out:
        try:
            block = base64.b64decode(out["sealed"], validate=True)
            data = json.loads(cipher(password, block[:16], block[16:28]).decrypt_and_verify(block[44:], block[28:44]))
        except (ValueError, TypeError, KeyError) as error:
            raise ValueError(tr("Incorrect passphrase or damaged connection file.")) from error
    else:
        data = out.get("connection")
    data = credentials(data)
    if data["name"] != out["name"]:
        raise ValueError(tr("Invalid R2 connection file."))
    return data


class Connections:
    def __init__(self, library):
        self.folder = Path(library).resolve() / "Connections"

    def path(self, identifier):
        if not HASH.fullmatch(identifier) or self.folder.resolve() != self.folder:
            raise ValueError(tr("Invalid R2 connection file."))
        return self.folder / (identifier + EXT)

    def keep(self, raw, password=""):
        values = unpack(raw, password)
        identifier = hashlib.sha256(raw).hexdigest()
        path = self.path(identifier)
        if not path.is_file() or path.read_bytes() != raw:
            atomic(path, raw)
        return identifier, values

    def saved(self):
        result = {}
        for path in self.folder.glob("*" + EXT):
            try:
                if HASH.fullmatch(path.stem) and path.stat().st_size <= 32768:
                    result[path.stem] = envelope(path.read_bytes())["name"]
            except (OSError, ValueError):
                continue
        return result

    def cache_path(self, identifier):
        return self.path(identifier).with_suffix(".books.sqlite")

    def passphrase(self, identifier):
        return LibrarySecret(self.path(identifier).with_suffix(".unlock"))

    def cached(self, identifier):
        path = self.cache_path(identifier)
        if not path.is_file():
            return {}
        try:
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA temp_store=MEMORY")
                return {key: validate_book(key, json.loads(data)) for key, data in db.execute("SELECT id,doc FROM books")}
        except (OSError, ValueError, sqlite3.Error, TypeError, KeyError):
            return {}

    def cache(self, identifier, books, *, complete):
        # Each book changes independently. A full refresh removes absent rows only after every page arrived.
        with closing(sqlite3.connect(self.cache_path(identifier))) as db, db:
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("CREATE TABLE IF NOT EXISTS books(id TEXT PRIMARY KEY,etag TEXT,doc BLOB NOT NULL)")
            known = dict(db.execute("SELECT id,etag FROM books")) if complete else {}
            for key, doc in books.items():
                if has_book(doc):
                    if key not in known or known[key] != doc.get("etag"):
                        db.execute("INSERT OR REPLACE INTO books VALUES(?,?,?)", (key, doc.get("etag"), encoded(doc)))
                else:
                    db.execute("DELETE FROM books WHERE id=?", (key,))
            if complete:
                db.executemany("DELETE FROM books WHERE id=?", ((k,) for k in known.keys()-books.keys()))

    def forget(self, identifier):
        self.passphrase(identifier).forget()
        self.path(identifier).unlink(missing_ok=True)
        self.cache_path(identifier).unlink(missing_ok=True)


def validate_book(key, doc):
    if (not BOOK.fullmatch(key) or not isinstance(doc, dict) or doc.get("format") != 1 or doc.get("id") != key
            or not isinstance(doc.get("meta"), dict) or not isinstance(doc.get("editions"), dict)):
        raise ValueError(tr("Invalid cloud book record."))
    if not all(isinstance(k, str) and isinstance(v, (str, int, float)) for k, v in doc["meta"].items()):
        raise ValueError(tr("Invalid cloud book record."))
    cover = doc.get("cover", "")
    if not isinstance(cover, str) or len(cover) > 512 * 1024:
        raise ValueError(tr("Invalid cloud book record."))
    if cover:
        base64.b64decode(cover, validate=True)
    for digest, edition in doc["editions"].items():
        if (not HASH.fullmatch(digest) or not isinstance(edition, dict) or not TOKEN.fullmatch(str(edition.get("object", "")))
                or not isinstance(edition.get("size"), int) or edition["size"] <= 0 or not isinstance(edition.get("name"), str)):
            raise ValueError(tr("Invalid cloud book record."))
    return doc


def empty_book(key):
    return validate_book(key, {"format": 1, "id": key, "meta": {}, "editions": {}})


def has_book(doc):
    return bool(doc and not doc.get("deleted"))


def error_code(error):
    return str(getattr(error, "response", {}).get("Error", {}).get("Code", ""))


class Conflict(ValueError):
    def __init__(self):
        super().__init__(tr("The cloud copy changed on another device. Refresh and try again."))



def transfer(path, bucket, key, callback, *, client):
    from boto3.s3.transfer import TransferConfig
    client.upload_file(str(path), bucket, key, Callback=callback,
                       Config=TransferConfig(use_threads=False, preferred_transfer_client="classic"))


class Store:
    def __init__(self, values, client=None):
        values = credentials(values)
        self.bucket = values["bucket"]
        self.prefix = values["prefix"] + "/" if values["prefix"] else ""
        if client is None:
            import boto3
            from botocore.config import Config
            config = Config(signature_version="s3v4", connect_timeout=8, read_timeout=30,
                            retries={"total_max_attempts": 3}, s3={"addressing_style": "path"},
                            request_checksum_calculation="when_required", response_checksum_validation="when_required")
            client = boto3.client("s3", endpoint_url=values["endpoint"], region_name="auto",
                                  aws_access_key_id=values["access"], aws_secret_access_key=values["secret"], config=config)
        self.client = client

    def objects(self, prefix):
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=self.prefix + prefix):
            yield from page.get("Contents", ())

    def record(self, key):
        if not BOOK.fullmatch(key):
            raise ValueError(tr("Invalid cloud book record."))
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self.prefix + "books/" + key + ".json")
        except Exception as error:
            if error_code(error) in ("NoSuchKey", "404", "NotFound"):
                return None, None
            raise
        with closing(response["Body"]) as body:
            data = body.read(MAX_BOOK + 1)
        if len(data) > MAX_BOOK:
            raise ValueError(tr("Invalid cloud book record."))
        doc = validate_book(key, json.loads(data))
        doc["etag"] = response["ETag"]
        return doc, response["ETag"]

    def catalog(self, previous, *, progress=None):
        found = {}
        checked = 0
        for item in self.objects("books/"):
            if progress:
                progress(checked)
            name = item["Key"][len(self.prefix + "books/"):]
            if not re.fullmatch(r"JM[0-9]+\.json", name):
                continue
            key = name[:-5]
            doc = previous.get(key)
            if not doc or doc.get("etag") != item["ETag"]:
                doc, _ = self.record(key)
            if has_book(doc):
                found[key] = doc
            checked += 1
        if progress:
            progress(checked)
        return found

    def probe(self):
        sample = self.client.list_objects_v2(Bucket=self.bucket, Prefix=self.prefix + "books/", MaxKeys=1)
        for obj in sample.get("Contents", ()):
            name = obj["Key"][len(self.prefix + "books/"):]
            if re.fullmatch(r"JM[0-9]+\.json", name):
                self.record(name[:-5])
        key = self.prefix + "probes/" + uuid.uuid4().hex
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=b"", IfNoneMatch="*")
        except Exception as error:
            if error_code(error) in ("403", "AccessDenied", "Unauthorized"):
                return False
            raise
        self.client.delete_object(Bucket=self.bucket, Key=key)
        return True

    def change(self, key, update, expected_etag=None):
        for _ in range(5):
            old, etag = self.record(key)
            if expected_etag is not None and expected_etag != etag:
                raise Conflict()
            doc = deepcopy(old) if has_book(old) else empty_book(key)
            doc.pop("etag", None)
            before = deepcopy(doc)
            update(doc)
            if doc == before and old is not None:
                return old
            content = encoded(doc)
            if len(content) > MAX_BOOK:
                raise ValueError(tr("Invalid cloud book record."))
            try:
                response = self.client.put_object(Bucket=self.bucket, Key=self.prefix + "books/" + key + ".json",
                                                  Body=content, ContentType="application/json",
                                                  **({"IfMatch": etag} if etag else {"IfNoneMatch": "*"}))
            except Exception as error:
                if error_code(error) in ("412", "PreconditionFailed", "409", "ConditionalRequestConflict"):
                    continue
                raise
            doc["etag"] = response["ETag"]
            return doc
        raise Conflict()

    def object_key(self, key, edition):
        if not BOOK.fullmatch(key) or not TOKEN.fullmatch(edition["object"]):
            raise ValueError(tr("Invalid cloud book record."))
        return self.prefix + "files/" + key + "/" + edition["object"] + ".zip"

    def stream(self, object_key, target, check, progress=None):
        response = self.client.get_object(Bucket=self.bucket, Key=object_key)
        digest = hashlib.sha256()
        count = 0
        with closing(response["Body"]) as body:
            while True:
                check()
                block = body.read(CHUNK)
                if not block:
                    break
                digest.update(block)
                if target is not None:
                    target.write(block)
                count += len(block)
                if progress:
                    progress(count, response.get("ContentLength", 0))
        return digest.hexdigest(), count

    def fetch(self, key, digest, edition, path, check, progress=None):
        with Path(path).open("wb") as target:
            actual = self.stream(self.object_key(key, edition), target, check, progress)
        if actual != (digest, edition["size"]):
            raise ValueError(tr("The cloud ZIP failed its size or SHA-256 check."))

    def publish(self, key, path, digest, name, meta, cover, check, *, manifest=None, previous=None, progress=None, repair=False):
        """Publish a verified immutable object. Only the conditional book write makes it visible."""
        current, _ = self.record(key)
        available = current["editions"] if has_book(current) else {}
        if digest in available and not repair:
            try:
                result = self.client.head_object(Bucket=self.bucket,Key=self.object_key(key,available[digest]))
                repair = result["ContentLength"] != available[digest]["size"] or result["ETag"] != available[digest].get("etag")
            except Exception as error:
                if error_code(error) not in ("404","NoSuchKey","NotFound"):
                    raise
                repair = True
        edition = None if repair else available.get(digest)
        if edition is None:
            label = available.get(previous, {}).get("name") or name
            edition = {"name": label, "size": path.stat().st_size, "object": uuid.uuid4().hex}
            obj = self.object_key(key, edition)
            sent = 0
            def uploaded(count):
                nonlocal sent
                check()
                sent += count
                if progress:
                    progress(sent, edition["size"])
            check()
            try:
                transfer(path, self.bucket, obj, uploaded, client=self.client)
                edition["etag"] = self.client.head_object(Bucket=self.bucket, Key=obj)["ETag"]
                if self.stream(obj, None, check) != (digest, edition["size"]):
                    raise ValueError(tr("The cloud ZIP failed its size or SHA-256 check."))
            except Exception:
                self.client.delete_object(Bucket=self.bucket, Key=obj)
                raise
        def update(doc):
            versions = doc["editions"]
            if previous and previous != digest:
                if previous not in versions:
                    if digest not in versions:
                        raise Conflict()
                else:
                    del versions[previous]
            if repair and versions.get(digest) == available.get(digest):
                versions[digest] = dict(edition)
            if edition == available.get(digest) and digest not in versions:
                # A concurrent deletion retired this particular immutable object.
                raise Conflict()
            item = versions.setdefault(digest, dict(edition))
            if manifest:
                other_managed = any(h != digest and e.get("manifest") for h, e in versions.items())
                if other_managed and previous:
                    raise Conflict()
                if not other_managed:
                    item["manifest"] = manifest
            doc["meta"].update({k: v for k, v in meta.items() if v and not doc["meta"].get(k)})
            if cover and not doc.get("cover"):
                doc["cover"] = cover
        try:
            check()
            doc = self.change(key, update)
        except Exception:
            if edition == available.get(digest):
                raise
            # A timed-out write may have committed. Re-read before removing our staging object.
            observed, _ = self.record(key)
            reference = observed["editions"].get(digest, {}) if has_book(observed) else {}
            if reference.get("object") != edition["object"]:
                self.client.delete_object(Bucket=self.bucket, Key=self.object_key(key, edition))
                raise
            doc = observed
        if repair and digest in available and doc["editions"][digest]["object"] == edition["object"]:
            self.client.delete_object(Bucket=self.bucket, Key=self.object_key(key, available[digest]))
        if previous and previous != digest and previous in available:
            self.client.delete_object(Bucket=self.bucket, Key=self.object_key(key, available[previous]))
        if doc["editions"][digest]["object"] != edition["object"] and edition != available.get(digest):
            self.client.delete_object(Bucket=self.bucket, Key=self.object_key(key, edition))
        return doc

    def retire(self, key, digests):
        """Take the editions named by digests out of the book key and delete their ZIPs; its other editions stay.
        A book keeps at least one edition here: remove() takes the whole book. Raises Conflict when one of them is
        no longer there, or no other edition would be left."""
        digests = set(digests)
        taken = {}
        def update(doc):
            versions = doc["editions"]
            if not digests <= set(versions) or not set(versions) - digests:
                raise Conflict()
            taken.clear()
            for digest in digests:
                taken[digest] = versions.pop(digest)
        doc = self.change(key, update)
        # The record no longer names them, so nobody fetches them any more.
        for edition in taken.values():
            self.client.delete_object(Bucket=self.bucket, Key=self.object_key(key, edition))
        return doc

    def remove(self, key, expected):
        def update(doc):
            if doc["editions"] != expected["editions"]:
                raise Conflict()
            doc.clear()
            doc.update(empty_book(key), deleted=True)
        original, _ = self.record(key)
        doc = self.change(key, update, expected.get("etag")) if has_book(original) else original
        for e in expected["editions"].values():
            self.client.delete_object(Bucket=self.bucket, Key=self.object_key(key, e))
        return doc


def location(local, remote, listed, bound, verified):
    if bound and not verified:
        return tr("Local · cloud unverified") if local else tr("Cloud unverified")
    if local and remote:
        return tr("Local and cloud") if local == remote else tr("Different editions")
    if local:
        return tr("Local only")
    if remote:
        return tr("Cloud only")
    return tr("Catalog only") if listed else tr("Not in library")
