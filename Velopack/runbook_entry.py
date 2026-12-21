import velopack


def run() -> int:
    # Must come first: Velopack starts the app with its own arguments to install, update and uninstall,
    # handles them here and exits. On a normal start it returns at once.
    velopack.App().run()
    from poe2_standalone_overlay import main

    return main()


if __name__ == "__main__":
    raise SystemExit(run())
