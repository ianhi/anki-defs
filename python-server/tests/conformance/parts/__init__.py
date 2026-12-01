"""Registry parts: one module per area, each exporting ``FUNCTIONS: dict[str, Function]``.

``registry.py`` imports every module here and merges them (a duplicate name fails), so adding
an area means adding one file.
"""
