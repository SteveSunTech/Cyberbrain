#!/usr/bin/env python3
"""Entry point: python3 scripts/xbrain_cli.py <command>. No third-party packages needed."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xbrain.cli import main  # noqa: E402

main()
