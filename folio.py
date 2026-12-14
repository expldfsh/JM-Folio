"""JMFolio source and PyInstaller entry point."""
import sys


def main():
    if sys.argv[1:2] == ["--install-launcher"]:
        from jmfolio.app_paths import FROZEN, install_linux_launcher

        if not (FROZEN and sys.platform.startswith("linux")) or len(sys.argv) > 3:
            raise SystemExit("Run JMFolio --install-launcher [directory] from the extracted Linux package.")
        try:
            print(install_linux_launcher(sys.argv[2] if len(sys.argv) == 3 else None))
        except OSError as error:
            raise SystemExit(str(error)) from error
        return

    from jmfolio.desktop.bootstrap import create_root

    root = create_root()
    from jmfolio.desktop.app import run

    run(root)


if __name__ == "__main__":
    main()
