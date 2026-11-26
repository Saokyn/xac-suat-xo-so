# -*- coding: utf-8 -*-
"""Import các thư viện runtime để PyInstaller gom vào _internal.

Không import gói xsxs — mã app nằm ngoài, trong app/xsxs.zip.
"""
import hashlib
import html
import http.cookiejar
import json
import logging
import sqlite3
import ssl
import struct
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zoneinfo

import numpy  # noqa: F401
import numpy.linalg  # noqa: F401
import tzdata  # noqa: F401

from PySide6 import QtCore, QtGui, QtNetwork, QtWidgets  # noqa: F401
