"""Cable tray fuctions."""

__author__ = "IvaSerge"
__status__ = "Development"

# ================ system imports
import clr
import System

# ================ Revit imports
clr.AddReference('RevitAPI')
import Autodesk
from Autodesk.Revit.DB import *
from Autodesk.Revit.DB import BuiltInCategory

# ================ Python imports
import collections
from collections import deque
from System.Collections.Generic import List

# ================ local imports
import graph
from graph import *
import vector


def param_by_cat(_bic, _name):
	"""Get parametr by category and parameter Name

	args:
		_bic (BuiltiInCategory.OST_xxx): category
		_name (str): parameter name
	return:
		Autodesk.Revit.DB.Parameter: parameter
	"""
	# check Type parameter
	elem = FilteredElementCollector(doc).\
		OfCategory(_bic).\
		WhereElementIsElementType().\
		FirstElement()
	param = elem.LookupParameter(_name)
	if param:
		return param

	# check instance parameter
	# ATTENTION! instance is first in!
	# Be sure that all instances has the parameter.
	elem = FilteredElementCollector(doc).\
		OfCategory(_bic).\
		WhereElementIsNotElementType().\
		FirstElement()
	param = elem.LookupParameter(_name)
	if param:
		return param

	# Not found
	return None


def category_by_bic_name(doc, _bicString):
	bic_value = System.Enum.Parse(BuiltInCategory, _bicString)
	return Autodesk.Revit.DB.Category.GetCategory(doc, bic_value)


# Same roles as TrayNet.NetCategories in the C# add-in.
# Add a name here to support pipes or ducts. Do not hardcode categories in methods.
CURVE_CATEGORIES = ["OST_CableTray", "OST_Conduit"]
FITTING_CATEGORIES = ["OST_CableTrayFitting", "OST_ConduitFitting"]
def net_param_name():
	import parameter_settings
	return parameter_settings.name(parameter_settings.NET_ID)


def all_category_names():
	return CURVE_CATEGORIES + FITTING_CATEGORIES


def _category_id(_bic_name):
	cat = category_by_bic_name(doc, _bic_name)
	if not cat:
		raise ValueError(
			"Category \"%s\" is missing in the document. Category is not supported." % _bic_name)
	return cat.Id


def _is_in_names(elem, names):
	if not elem or not elem.Category:
		return False
	elem_id = elem.Category.Id
	for name in names:
		if elem_id == _category_id(name):
			return True
	return False


def is_curve(elem):
	return _is_in_names(elem, CURVE_CATEGORIES)


def is_fitting(elem):
	return _is_in_names(elem, FITTING_CATEGORIES)


def is_known_category(elem):
	return is_curve(elem) or is_fitting(elem)


def parameter_id_by_name(param_name):
	"""Shared/project parameter id. Does not require a cable tray to exist."""
	collector = FilteredElementCollector(doc).OfClass(ParameterElement)
	for pe in collector:
		if pe.Name == param_name:
			return pe.Id
	return None


def instances_by_net_name(net_name):
	"""All curve and fitting instances whose Cable Tray ID equals net_name."""
	param_id = parameter_id_by_name(net_param_name())
	if not param_id:
		import parameter_settings
		raise ValueError(parameter_settings.missing_message(net_param_name()))

	pvp = ParameterValueProvider(param_id)
	frule = FilterStringRule(pvp, FilterStringEquals(), net_name)
	param_filter = ElementParameterFilter(frule)

	cat_ids = List[ElementId]()
	for name in all_category_names():
		cat_ids.Add(_category_id(name))
	multi = ElementMulticategoryFilter(cat_ids)
	main_filter = LogicalAndFilter(multi, param_filter)

	return list(
		FilteredElementCollector(doc).
		WherePasses(main_filter).
		WhereElementIsNotElementType().
		ToElements())


def _collect_by_names(names):
	cat_ids = List[ElementId]()
	for name in names:
		cat_ids.Add(_category_id(name))
	multi = ElementMulticategoryFilter(cat_ids)
	return list(
		FilteredElementCollector(doc).
		WherePasses(multi).
		WhereElementIsNotElementType().
		ToElements())


def collect_curve_instances():
	return _collect_by_names(CURVE_CATEGORIES)


def collect_net_instances():
	return _collect_by_names(all_category_names())


class TrayNet():
	"""A class to represent conntected cable tray net"""
	def __init__(self, net_name):
		"""Create TrayNet by name
		args:
			net_name (str):
			The name of the net, that can be found in
			"Cable Tray ID" parameter
		"""
		self.name = net_name
		self.instances = None
		self.nodes = None
		self.graph = None
		self.get_tray_relations()

	@staticmethod
	def get_connector_points(instance):
		# Curve categories: connector origins. Fittings: insertion point.
		# Same contract as C# GetLocationPoint. Category list decides the role.
		if is_curve(instance):
			points = [connector.Origin for connector in instance.ConnectorManager.Connectors]
		elif is_fitting(instance) and instance.Location:
			points = [instance.Location.Point]
		else:
			raise ValueError(
				"Element \"%s\" (Id %s). Category is not supported." % (
					instance.Name, instance.Id.ToString()))

		# More than two connectors is allowed. PathFinder keeps the two nearest.
		return points

	@staticmethod
	def _get_all_reference(_inst):
		reference_list = list()
		elem = _inst

		if not is_known_category(elem):
			cat_name = elem.Category.Name if elem.Category else "(no category)"
			error_value = "Element \"%s\" (Id %s). Category \"%s\" is not supported." % (
				elem.Name, elem.Id.ToString(), cat_name)
			print(error_value)
			raise ValueError(error_value)

		# CableTray, Conduit, Pipe and Duct are MEP curves. Fittings are family instances.
		if is_curve(elem):
			elem_con_manager = elem.ConnectorManager
		else:
			elem_con_manager = elem.MEPModel.ConnectorManager

		elem_cons = elem_con_manager.Connectors

		for connector in elem_cons:
			elem_ref = connector.AllRefs
			if elem_ref:
				for ref in elem_ref:
					reference_list.append(ref.Owner)
		return reference_list

	def get_tray_relations(self):
		"""Get relations between cable trays and fittings

		Relations are represented as pairs of neighbors.\n
		It is possible more than 1 neighbor.\n
		Example: A-B, A-C means that object A is connected to B and C
		all conections are bi-directional. A-B and B-A would be created

		return:
			relation_list: list of pairs
		"""

		# Membership is the category dictionary, not "first cable tray".
		# A conduit-only net is valid if its Cable Tray ID matches.
		found = instances_by_net_name(self.name)
		if not found:
			raise ValueError("Net has no instances: " + self.name)

		self.instances = list(found)
		known_ids = [elem.Id.ToString() for elem in self.instances]
		elems_to_ceck = collections.deque([self.instances[0]])
		outlist = list()
		elems_checked = list()

		while elems_to_ceck:
			elem_current = elems_to_ceck.popleft()
			current_key = elem_current.Id.ToString()
			if current_key in elems_checked:
				continue
			elems_checked.append(current_key)
			elem_refs = self._get_all_reference(elem_current)
			if not elem_refs:
				continue
			for elem in elem_refs:
				if elem.Id.ToString() == current_key:
					continue
				import parameter_settings
				name_param = parameter_settings.require(elem, parameter_settings.NET_ID)
				name_val = name_param.AsString()
				if name_val != self.name:
					raise ValueError(
						"Element do not has correct \"%s\". Check: %s, ElementId: %s" % (
							parameter_settings.name(parameter_settings.NET_ID),
							self.name, elem.Id.ToString()))
				if elem.Id.ToString() not in known_ids:
					raise ValueError(
						"Element \"%s\" (Id %s) is not in net %s." % (
							elem.Name, elem.Id.ToString(), self.name))
				elems_to_ceck.append(elem)
				outlist.append([elem_current.Id, elem.Id])

		if len(elems_checked) != len(self.instances):
			missing = [item for item in known_ids if item not in elems_checked]
			raise ValueError(
				"Duplicates of system found. Check: %s, IDs to check: %s" % (
					self.name, ",".join(missing)))

		self.nodes = outlist
		if self.nodes:
			self.graph = Graph(self.nodes)
		return elems_checked

	@staticmethod
	def get_shortest_distance(inst_from, inst_to):
		inst_from_points = TrayNet.get_connector_points(inst_from)
		inst_to_points = TrayNet.get_connector_points(inst_to)
		min_dist = 1000000
		for from_point in inst_from_points:
			for to_point in inst_to_points:
				distance = from_point.DistanceTo(to_point)
				if distance < min_dist:
					min_dist = distance
					nearest_pnt = from_point
		return min_dist, nearest_pnt

	@staticmethod
	def find_nearest_pnt(current_net, next_net):
		"""Search for nearest instance to the next net

		return:
			nearest_pnt (XYZ): clothest to the next_net point
		"""

		current_instances = current_net.instances
		next_instances = next_net.instances

		min_dist = 1000000
		# not very optimal all-to-all distances comparasion
		for c_inst in current_instances:
			for n_inst in next_instances:
				distance = TrayNet.get_shortest_distance(c_inst, n_inst)
				if distance[0] < min_dist:
					nearest_pair = c_inst, n_inst
					min_dist = distance[0]
		nearest_pnt = TrayNet.get_shortest_distance(
			nearest_pair[0], nearest_pair[1])
		return nearest_pnt[1]


global doc  # type: ignore
