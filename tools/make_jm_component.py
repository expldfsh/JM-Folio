"""Pack a JM component: the jmcomic installed in this environment with JMFolio's jm_source.py.

    python tools/make_jm_component.py <version> [output folder]

The version is the jmcomic version, with -N added when only jm_source.py changed (2.7.13, 2.7.13-1).
Check the new jmcomic with JMFolio first, then add the ZIP to the latest release with
tools/make_update_manifest.py --component. Copies of JMFolio whose interface matches download it
with their next update check and use it for the next JM task.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jmfolio.updates import components  # noqa: E402


def main(version, output="."):
    import jmcomic
    if version.split("-")[0] != jmcomic.__version__:
        raise SystemExit(f"The installed jmcomic is {jmcomic.__version__}; the component version must start with it.")
    target = Path(output) / f"jm-component-{version}.zip"
    components.make(Path(jmcomic.__file__).parent, ROOT / "jmfolio" / "jm" / "jm_source.py", target, version)
    info = components.package_info(target)
    print(f"Wrote {target} (interface {info['interface']}, {target.stat().st_size} bytes).")
    return target


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(*sys.argv[1:3])
