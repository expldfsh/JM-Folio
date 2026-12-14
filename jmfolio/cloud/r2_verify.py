"""Verify the copies that actually exist, using the JM edition's ordered chapters as its history."""

import zipfile

from jmfolio.i18n import tr
from jmfolio.library.library_sync import Edition, inspect_editions, matching_edition, earlier_edition
from jmfolio.cloud.r2_library import Conflict, error_code, has_book


def verify_cloud(store, key, local, session, folder, download, inspect_zip, fields, writable, check, control):
    """Worker thread. Stage one verified ZIP for the GUI only when there is a local copy to maintain."""
    doc, _ = store.record(key)
    if not has_book(doc):
        raise Conflict()
    editions = doc["editions"]
    result = {"doc": doc, "healthy": inspect_editions(local, check), "changes": []}
    managed = next(((h, e) for h, e in editions.items() if e.get("manifest")), None)
    local_jm = next((e for e in local if e.manifest), None)
    reading = session.open_comic(key[2:]) if local or editions else None
    details = dict(reading.details) if reading else session.lookup(key[2:])
    manifest = reading.manifest(control) if reading else None
    if manifest:
        details["pages"] = sum(len(names) for _, names in manifest)
    meta = fields(details, details.get("pages"))
    result["details"] = details
    existing = {}
    damaged = set()
    for digest, edition in editions.items():
        check()
        # Check each archive and its page CRCs in scratch; keep only a JM ZIP needed by a local edition.
        keep = managed and digest == managed[0] and local and (
            digest not in result["healthy"] or local_jm and local_jm.fingerprint != digest)
        path = folder / (digest + ".zip")
        try:
            store.fetch(key, digest, edition, path, check)
            names = inspect_zip(path)
            candidate = Edition(digest, path, names, None, None)
            if not inspect_editions([candidate], check):
                raise ValueError(tr("The downloaded ZIP did not pass its page check."))
            if keep:
                existing[digest] = path
        except Exception as error:
            if not isinstance(error, (ValueError, zipfile.BadZipFile)) and error_code(error) not in ("404", "NoSuchKey", "NotFound"):
                raise
            damaged.add(digest)
        finally:
            if digest not in existing:
                path.unlink(missing_ok=True)
    if any(h in damaged for h in editions if not managed or h != managed[0]):
        raise ValueError(tr("A personal cloud edition is damaged. Upload the original ZIP to repair it."))
    latest = managed and managed[1]["manifest"] == manifest and managed[0] not in damaged
    needs_jm = bool(manifest and (managed and not latest or not managed and (
        not doc.get("observed") or doc["observed"] != manifest or local_jm and local_jm.manifest != manifest)))
    archive = None
    if needs_jm:
        archive = download()
        manifest = archive["details"]["manifest"]
        digest = archive["prepared"][1]
        # An unknown import is personal until its bytes match JM or a later JM release is observed.
        publish = bool(editions and (managed or digest in editions or doc.get("observed") and doc["observed"] != manifest))
        matching_cloud_zip = not managed and digest in editions
        if not publish and not managed and editions:
            candidates = []
            for h, item in editions.items():
                path = folder / (h + ".zip")
                store.fetch(key, h, item, path, check)
                candidates.append(Edition(h, path, inspect_zip(path), None, None))
            match = matching_edition(candidates, set(editions), archive["zip"], archive["prepared"][0], digest, check)
            prior, extended = (None, False) if match else earlier_edition(
                candidates, set(editions), archive["zip"], archive["prepared"][0], check)
            if match:
                # Identical reading pages do not make the ZIP interchangeable: an import can contain
                # a custom filename or attachments. Track the original bytes just as the local check does.
                matching_cloud_zip = True
                digest = match.fingerprint
                archive = dict(archive, zip=match.path, prepared=(match.pages, digest), pages=len(match.pages))
                managed = (digest, editions[digest])
            elif prior:
                managed = (prior.fingerprint, editions[prior.fingerprint])
            publish = bool(match or prior or extended)
        if publish and writable:
            cover = doc.get("cover", "")
            doc = store.publish(key, archive["zip"], digest, key + ".zip", meta, cover, check,
                                manifest=manifest, previous=managed[0] if managed else None,
                                repair=bool(managed and managed[0] in damaged))
            result["doc"] = doc
        elif publish and not matching_cloud_zip:
            result["notice"] = tr("JM has an update. Cloud write access is required.")
            archive = None
            if managed and managed[1].get("manifest") and managed[0] not in damaged:
                # A read-only connection can reuse the published ZIP, but cannot roll a locally current
                # JM edition back to the stale cloud revision.
                latest = not local_jm or local_jm.manifest != manifest
    if latest and local and (not local_jm or local_jm.fingerprint != managed[0] or managed[0] not in result["healthy"]):
        digest, edition = managed
        path = existing.get(digest)
        if path is None:
            path = folder / (digest + ".zip")
            store.fetch(key, digest, edition, path, check)
        pages = inspect_zip(path)
        archive = {"zip": path, "prepared": (pages, digest), "pages": len(pages),
                   "details": {**details, "manifest": edition["manifest"]}}
    if not managed and local and archive is None and local_jm and local_jm.manifest != manifest:
        archive = download()
    if writable:
        expected = result["doc"]
        def metadata(current):
            if current["editions"] != expected["editions"] or current["meta"] != expected["meta"]:
                raise Conflict()
            current["meta"].update({k: v for k, v in meta.items() if v})
            if not managed and manifest:
                current["observed"] = manifest
        result["doc"] = store.change(key, metadata)
    if local and archive:
        names, digest = archive["prepared"]
        match = matching_edition(local, result["healthy"], archive["zip"], names, digest, check)
        result.update(download=archive, match=match)
        if not local_jm and not match:
            previous, extended = earlier_edition(local, result["healthy"], archive["zip"], names, check)
            changed = any(e.observed and e.observed != archive["details"]["manifest"] for e in local)
            result.update(previous=previous, baseline_only=not (extended or changed or len(result["healthy"]) < len(local)))
    result["archive_status"] = result.get("notice") or tr("Cloud editions verified")
    return result
