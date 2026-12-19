"""Cable catalogues shared with the C# add-in.

Edit these two files. Both scripts read them:
  C:\\06 RevitScripts\\ChangeSysPath\\ChangeSysPath\\CableCatalogue.json
  C:\\06 RevitScripts\\ChangeSysPath\\ChangeSysPath\\CableCatalogue_AL.json
The C# add-in copies them next to the DLL on build. Dynamo reads the source files directly.
"""

import os
import re

try:
	import json
except ImportError:
	import sys
	sys.path.append(r"C:\Program Files (x86)\IronPython 2.7\Lib")
	import json


SHARED_DIR = r"C:\06 RevitScripts\ChangeSysPath\ChangeSysPath"
CU_FILE = "CableCatalogue.json"
AL_FILE = "CableCatalogue_AL.json"
ALUMINIUM_TYPES = ["NAYCWY", "NAYY"]

_cu = None
_al = None


def _script_dir():
	return os.path.dirname(os.path.abspath(__file__))


def _resolve(file_name):
	"""Prefer the shared C# folder so one JSON serves both scripts."""
	candidates = [
		os.path.join(SHARED_DIR, file_name),
		os.path.join(_script_dir(), file_name),
	]
	for path in candidates:
		if os.path.isfile(path):
			return path
	raise ValueError("JSON file not found: %s" % file_name)


def _read_json(path):
	handle = open(path, "r")
	try:
		text = handle.read()
	finally:
		handle.close()
	return json.loads(text)


def load_catalogue(file_name):
	return _read_json(_resolve(file_name))


def catalogues():
	global _cu, _al
	if _cu is None:
		_cu = load_catalogue(CU_FILE)
		_al = load_catalogue(AL_FILE)
	return _cu, _al


def is_aluminium(text):
	if not text:
		return False
	upper = text.upper()
	for name in ALUMINIUM_TYPES:
		if name.upper() in upper:
			return True
	return False


def cable_size_key(text):
	"""Same key extraction as SetTrayParameters in C#."""
	if not text:
		return text
	runs = re.search(r"\d+\s+runs\s+of\s+.+", text, re.IGNORECASE)
	if runs:
		return runs.group(0).strip()
	plain = re.search(r"\d+-#.+", text, re.IGNORECASE)
	if plain:
		return plain.group(0).strip()
	return text.strip()


def find_cable(text):
	"""
	Return the JSON record: Diameter_mm, Width_mm, Weight_kg_m.
	Aluminium types use CableCatalogue_AL.json. Everything else uses copper.
	"""
	cu, al = catalogues()
	catalogue = al if is_aluminium(text) else cu
	size_key = cable_size_key(text)
	info = catalogue.get(size_key)
	if info is None and size_key != text.strip():
		info = catalogue.get(text.strip())
	if info is None:
		raise ValueError("Cable not in catalogue \n %s" % text)
	if "Width_mm" not in info:
		info = dict(info)
		info["Width_mm"] = info.get("Diameter_mm", 0)
	return info


def get_cable(section):
	"""
	Compatible with the old list callers: [key, diameter, weight, width].
	"""
	info = find_cable(section)
	diameter = info.get("Diameter_mm", 0)
	weight = info.get("Weight_kg_m", 0)
	width = info.get("Width_mm", diameter)
	return [section, diameter, weight, width]
