import sys

if sys.version_info < (3, 10):  # before importing the app: older Pythons can't even read some of its libraries
    sys.exit("This app needs Python 3.10 or newer (this is %d.%d). Install a newer Python from python.org, "
             "then run setup again." % sys.version_info[:2])

from app.main import main

if __name__ == "__main__":
    sys.exit(main())
