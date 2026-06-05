import sys
import os

# Make the repository package importable from tests/.
ROOT = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(ROOT, "function"))
