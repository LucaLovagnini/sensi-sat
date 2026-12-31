"""The toy archipelago: three tiny invented islands, in the real format of every source.

The code that reads the sources needs about 13 GiB of downloads, so on GitHub it never ran in
a test (issue #47). `make.py` writes the same formats at a size where every area can be worked
out by hand, `server.py` answers for the producers' servers, and the `toy` fixture in
`tests/conftest.py` puts the package to work on them, in a temporary folder.
"""
