import sys


def log_version() -> None:
    print(f"Python {sys.version} on {sys.platform}")
    print(f"{sys.version.split()[0]} {sys.platform}")
