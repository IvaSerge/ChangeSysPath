"""Revit names of user parameters. Same list as the C# ParametersToSet.json."""

import os

try:
	import json
except ImportError:
	import sys
	sys.path.append(r"C:\Program Files (x86)\IronPython 2.7\Lib")
	import json

from Autodesk.Revit.DB import FilteredElementCollector, ParameterElement


NET_ID = "net id"
CABLE_DESCRIPTION = "cable description"
DISABLE_PATH_CHANGE = "disable path change"
CABLE_TRAY_FILL = "cable tray fill"
CABLE_TRAY_WEIGHT = "cable tray weight"
WIRE_SIZE = "wire size"
WIRE_INFO = "wire info"

_names = None


def _project_folder():
	return os.path.dirname(os.path.abspath(__file__))


def load():
	"""Read ParametersToSet.json once from the folder that contains this project."""
	global _names
	if _names is not None:
		return _names
	path = os.path.join(_project_folder(), "ParametersToSet.json")
	if not os.path.isfile(path):
		raise ValueError("ParametersToSet.json is not found in %s" % _project_folder())
	handle = open(path, "r")
	try:
		loaded = json.loads(handle.read())
	finally:
		handle.close()
	if not loaded:
		raise ValueError("ParametersToSet.json is empty or invalid.")
	_names = loaded
	return _names


def name(key):
	if _names is None:
		raise ValueError("ParametersToSet.json was not loaded.")
	revit_name = _names.get(key)
	if not revit_name:
		raise ValueError("ParametersToSet.json is missing \"%s\"." % key)
	return revit_name


def missing_message(revit_name):
	return "Parameter is not found in the project. Check parameter with name %s" % revit_name


def require(elem, key):
	"""Return the parameter. Raise if it is not on the element."""
	revit_name = name(key)
	param = elem.LookupParameter(revit_name)
	if not param:
		raise ValueError(missing_message(revit_name))
	return param


def ensure_in_project(doc):
	"""Read the JSON once, then stop if any name is missing from the Revit project."""
	load()
	collector = FilteredElementCollector(doc).OfClass(ParameterElement)
	found = set()
	for parameter in collector:
		found.add(parameter.Name)
	for key in _names:
		revit_name = name(key)
		if revit_name not in found:
			raise ValueError(missing_message(revit_name))
