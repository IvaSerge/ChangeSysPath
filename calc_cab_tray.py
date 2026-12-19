"""Cable tray fuctions."""

__author__ = "IvaSerge"
__status__ = "Development"

# ================ system imports
from os import system
import sys
import clr
import System

# ================ Revit imports
clr.AddReference('RevitAPI')
import Autodesk
from Autodesk.Revit.DB import *
from Autodesk.Revit.DB import BuiltInCategory

# ================ Python imports
import collections
from collections import defaultdict
import math
import re
from re import *

# ================ local imports
import vector
from vector import *

catalogue_errors = []
import cab_tray
import parameter_settings
from cab_tray import *
import cable_catalogue
from cable_catalogue import *
import tray_catalogue
from tray_catalogue import *


def setup_param_value(elem, name, pValue):
	elem_status = WorksharingUtils.GetCheckoutStatus(doc, elem.Id)
	if elem_status == CheckoutStatus.OwnedByOtherUser:
		return None

	# custom parameter
	param = elem.LookupParameter(name)
	if not param:
		raise ValueError(parameter_settings.missing_message(name))

	if param:
		try:
			param.Set(pValue)
		except:
			pass
	return elem


def get_bip(paramName):
	return System.Enum.Parse(BuiltInParameter, paramName)


def category_by_bic_name(_bicString):
	global doc
	bic_value = System.Enum.Parse(BuiltInCategory, _bicString)
	return Autodesk.Revit.DB.Category.GetCategory(doc, bic_value)


def write_tray_sys_link(file_database, el_system):
	"""	Writes link info to data base file
	"""

	# get all connected cable trays for system
	if el_system.run_along_trays:
		tray_ids = set([
			i.Id.ToString() for i in el_system.run_along_trays
			if cab_tray.is_curve(i)])
	else:
		return None

	# open file for read/wirte.
	# db structure: TrayId, el_sys.Id[]
	with open(file_database, "r+") as f_db:
		data = f_db.read()
		for tray_id in tray_ids:
			# Search for TrayId
			check_list = re.findall(tray_id, data, flags=DOTALL)
			if check_list:
				# if ID found - add circuit ID to the row
				old_str = check_list[0]
				# dublicates now allowed
				if el_system.rvt_sys.Id.ToString() not in old_str:
					new_str = old_str + "," + el_system.rvt_sys.Id.ToString()
					data = data.replace(old_str, new_str)
			else:
				# if Id not - add new row: TrayId, el_sys.Id
				data = data + "\n" + tray_id + "," + el_system.rvt_sys.Id.ToString()
				f_db.seek(0)
				f_db.write(data)
				f_db.truncate()
		f_db.seek(0)
		f_db.write(data)
		f_db.truncate()

	return tray_ids


def write_path(file_database, el_system, path):
	"""	Writes path info to data base file
	"""

	out_str = "\n" + el_system

	for xyz_coords in path:
		x_coord = str(xyz_coords.X)
		y_coord = str(xyz_coords.Y)
		z_coord = str(xyz_coords.Z)

		out_str += ", " + x_coord
		out_str += ", " + y_coord
		out_str += ", " + z_coord

	# open file for read/wirte.
	# db structure: TrayId, el_sys.Id[]
	with open(file_database, "a") as f_db:
		f_db.write(out_str)

	return out_str


def get_tray_sys_link(doc, link_str):
	"""
		Find relation cable tray - electrical system.

		Search how much systems run through this cable tray
		OUT - tray, str(system1, system2...)
	"""

	if "," not in link_str:
		return None

	link_ids = link_str.split(",")
	# check if tray in the model
	try:
		tray = doc.GetElement(ElementId(int(link_ids.pop(0))))
	except:
		return None
	systems = list()
	# filtering out not existimg systems
	for link in link_ids:
		try:
			model_elem = doc.GetElement(ElementId(int(link)))
			systems.append(model_elem)
		except:
			pass
	return tray, systems


def calc_tray_filling(link):
	"""Calculate raceway filling in %. Round uses diameter, rectangle uses width x height."""
	tray = link[0]
	el_systems = link[1]
	if cab_tray.is_fitting(tray):
		return None
	section = get_cross_section(tray)
	cab_cross_section_list = [get_wire_crossection(x, section)
		for x in el_systems if x]
	cab_cross_section_list = [x for x in cab_cross_section_list if x]
	if cab_cross_section_list:
		total_cs = sum(cab_cross_section_list)
		fill_percent = int(math.ceil(total_cs * 100.0 / section["area"]))
		return tray, str(fill_percent)
	else:
		return None


def calc_tray_weight(link):
	"""Calculate cable tray weight in kg/m """
	tray = link[0]
	el_systems = link[1]
	weight_tray = Tray.get_tray_weight(tray)

	weight_cables = weight_tray
	for el_sys in el_systems:
		# Only for Power circuits
		wire_size = wire_description(el_sys)
		if not wire_size:
			continue

		# try to get wire type
		try:
			cab_weight = find_cable(wire_size).get("Weight_kg_m", 0)
			weight_cables += cab_weight
		except:
			# raise ValueError("Cable not in catalogue: %s" % wire_size)
			cab_weight = 0
			weight_cables += cab_weight

	return tray, str(int(round(weight_cables)))


def cable_size_key(text):
	"""Drop the cable type prefix so the key matches cable_catalogue."""
	if not text:
		return text
	runs = re.search(r"\d+\s+runs\s+of\s+.+", text, re.IGNORECASE)
	if runs:
		return runs.group(0).strip()
	plain = re.search(r"\d+-#.+", text, re.IGNORECASE)
	if plain:
		return plain.group(0).strip()
	return text.strip()


def occupied_by_cable(diameter_mm, width_mm, section):
	"""Same area rules as SetTrayParameters.GetTrayWeightAndFill in C#."""
	if width_mm is None:
		width_mm = diameter_mm
	if section["is_round"]:
		cable_size = diameter_mm if diameter_mm > width_mm else width_mm
		return math.pi * cable_size * cable_size / 4.0
	if diameter_mm < 23.0:
		return width_mm * diameter_mm
	return width_mm * section["height"]


def wire_description(el_sys):
	"""Cable Description first, same string C# uses to pick copper or aluminium."""
	desc = parameter_settings.require(el_sys, parameter_settings.CABLE_DESCRIPTION)
	if desc.AsString():
		return desc.AsString()
	if el_sys.SystemType == Autodesk.Revit.DB.Electrical.ElectricalSystemType.PowerCircuit:
		if el_sys.WireSizeString:
			return el_sys.WireSizeString
		param_list = el_sys.GetParameters("Cable Description_1")
		matched = [i for i in param_list if i.Id == ElementId(8961915)]
		if matched:
			return matched[0].AsString()
		return None
	cable_type = el_sys.LookupParameter("Cable Type")
	return cable_type.AsString() if cable_type else None


def get_wire_crossection(el_sys, section):
	"""Get cable cross-section of the system"""

	wire_size = wire_description(el_sys)
	if not wire_size:
		return 0

	try:
		info = find_cable(wire_size)
	except:
		message = "Cable is not in Catalogue: %s" % wire_size
		if message not in catalogue_errors:
			catalogue_errors.append(message)
		return 0

	return occupied_by_cable(
		info.get("Diameter_mm", 0),
		info.get("Width_mm", info.get("Diameter_mm", 0)),
		section)


def _length_mm(elem, bip):
	param = elem.get_Parameter(bip)
	if not param or not param.HasValue or param.StorageType != StorageType.Double:
		return None
	mm = vector.ft_to_mm(param.AsDouble())
	if mm <= 0.01:
		return None
	return mm


def _is_oval(elem):
	"""Oval must be rejected before Width x Height. An oval duct has those parameters too."""
	try:
		manager = elem.ConnectorManager
	except:
		return False
	if not manager:
		return False
	for connector in manager.Connectors:
		if connector.Shape == ConnectorProfileType.Oval:
			return True
	return False


def get_cross_section(elem):
	"""
	Container area in mm2.
	Round if a positive Diameter built-in exists.
	Rectangular if Width and Height exist.
	"""
	diameter_params = [
		BuiltInParameter.RBS_CONDUIT_DIAMETER_PARAM,
		BuiltInParameter.RBS_PIPE_DIAMETER_PARAM,
		BuiltInParameter.RBS_CURVE_DIAMETER_PARAM,
	]
	rect_params = [
		(BuiltInParameter.RBS_CABLETRAY_WIDTH_PARAM, BuiltInParameter.RBS_CABLETRAY_HEIGHT_PARAM),
		(BuiltInParameter.RBS_CURVE_WIDTH_PARAM, BuiltInParameter.RBS_CURVE_HEIGHT_PARAM),
	]

	for bip in diameter_params:
		diameter = _length_mm(elem, bip)
		if diameter:
			return {
				"is_round": True,
				"area": math.pi * diameter * diameter / 4.0,
				"height": 0.0,
			}

	if _is_oval(elem):
		raise ValueError(
			"Element \"%s\" (Id %s). Unusual cross-section is not supported." % (
				elem.Name, elem.Id.ToString()))

	for width_bip, height_bip in rect_params:
		width = _length_mm(elem, width_bip)
		height = _length_mm(elem, height_bip)
		if width and height:
			return {
				"is_round": False,
				"area": width * height,
				"height": height,
			}

	raise ValueError(
		"Element \"%s\" (Id %s). Neither Diameter nor Width x Height was found." % (
			elem.Name, elem.Id.ToString()))


def get_tray_size(tray):
	"""
	Get size of cable tray or fitting

	args:
		tray (FamilyInstance): tray or fitting
	return:
		width, height
	"""
	t_width_list = list()
	t_height_list = list()
	# Curve and fitting roles come from the same category list as the net search.
	if cab_tray.is_curve(tray):
		elem_con_manager = tray.ConnectorManager
	elif cab_tray.is_fitting(tray):
		elem_con_manager = tray.MEPModel.ConnectorManager
	else:
		raise ValueError(
			"Element \"%s\" (Id %s). Category is not supported." % (
				tray.Name, tray.Id.ToString()))

	elem_cons = elem_con_manager.Connectors
	for con in elem_cons:
		t_width_list.append(con.Width)
		t_height_list.append(con.Height)
	t_width = vector.ft_to_mm(min(t_width_list))
	t_height = vector.ft_to_mm(min(t_height_list))
	# width is max dimention
	max_width = t_width if t_width > t_height else t_height
	min_height = t_height if t_height < t_width else t_width
	return max_width, min_height


def set_tray_size(info_list):
	if not info_list:
		return None
	tray = info_list[0]
	tray_fill = str(info_list[1])
	p_name = parameter_settings.name(parameter_settings.CABLE_TRAY_FILL)
	setup_param_value(tray, p_name, tray_fill)


def set_tray_weight(info_list):
	if not info_list:
		return None
	tray = info_list[0]
	tray_weight = str(info_list[1])
	p_name = parameter_settings.name(parameter_settings.CABLE_TRAY_WEIGHT)
	setup_param_value(tray, p_name, tray_weight)


def set_tag(info_list):
	if not info_list:
		return None
	tray = info_list[0]
	from_to = info_list[1]
	wire_size = info_list[2]
	setup_param_value(tray, parameter_settings.name(parameter_settings.WIRE_SIZE), wire_size)
	setup_param_value(tray, parameter_settings.name(parameter_settings.WIRE_INFO), from_to)


def clean_tray_parameters(tray_list):
	"""
		Put \\s symbol to pre-defined parameters
	"""
	fill_name = parameter_settings.name(parameter_settings.CABLE_TRAY_FILL)
	weight_name = parameter_settings.name(parameter_settings.CABLE_TRAY_WEIGHT)
	size_name = parameter_settings.name(parameter_settings.WIRE_SIZE)
	info_name = parameter_settings.name(parameter_settings.WIRE_INFO)
	for tray in tray_list:
		setup_param_value(tray, fill_name, "")
		setup_param_value(tray, weight_name, "")
		setup_param_value(tray, size_name, "")
		setup_param_value(tray, info_name, "")


def tag_pair(el_sys):
	"""Same text as C# GetWireTypeBySystem: Cable Description, and Panel: CircuitNumber."""
	wire_size = ""
	desc = parameter_settings.require(el_sys, parameter_settings.CABLE_DESCRIPTION)
	if desc.AsString():
		wire_size = desc.AsString()
	elif el_sys.SystemType == Autodesk.Revit.DB.Electrical.ElectricalSystemType.PowerCircuit:
		wire_size = el_sys.WireSizeString or ""
	panel = el_sys.PanelName or ""
	number = el_sys.CircuitNumber or ""
	return wire_size, "%s: %s" % (panel, number)


def get_tags(link):
	tray = link[0]
	el_systems = [i for i in link[1] if i]
	pairs = [tag_pair(el_sys) for el_sys in el_systems]
	pairs.sort()
	size_string = "\r\n".join([pair[0] for pair in pairs])
	from_to_string = "\r\n".join([pair[1] for pair in pairs])
	return tray, from_to_string, size_string


global doc  # type: ignore
