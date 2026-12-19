"""Electrical systems fuctions."""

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
import operator
from operator import itemgetter, attrgetter
import itertools


# ================ local imports

import cab_tray
import parameter_settings
import graph
import vector
import path_finder
import calc_cab_tray
import cable_catalogue
import element_provider
from element_provider import ElementProvider
import tray_catalogue
import checkModel


def process_list(_func, _list):
	return map(
		lambda x: process_list(_func, x)
		if type(x) == list else _func(x), _list)


def flatten_list(data):
	# iterating over the data
	list_in_progress = data
	list_found = True

	while list_found:
		flat_list = list()
		list_found = False
		for i in list_in_progress:
			if isinstance(i, list):
				list_found = True
				# map(lambda x: flat_list.append(x), i)
				flat_list.extend(i)
			else:
				flat_list.append(i)
		list_in_progress = [x for x in flat_list]

	return list_in_progress


def sort_list_by_point(start_point, point_list):
	list_len = len(point_list)
	start_pnt_list = [start_point] * list_len
	calc_dist = zip(point_list, start_pnt_list)
	sort_dist = [x[0].DistanceTo(x[1]) for x in calc_dist]
	sort_list = zip(point_list, sort_dist)
	return [x[0] for x in sorted(sort_list, key=itemgetter(1))]


class ElSys():
	def __init__(self, el_sys_id, _is_reversed):
		"""
		Extended electrical system class
		"""
		self.Id = el_sys_id
		self.rvt_sys = doc.GetElement(el_sys_id)
		self.rvt_board = self.rvt_sys.BaseEquipment
		self.is_reversed = _is_reversed
		unsorted_members = [x for x in self.rvt_sys.Elements]
		unsorted_members.insert(0, self.rvt_board)
		self.rvt_members = self.sort_by_distance(unsorted_members)
		self.run_along_trays = None
		self.run_by_net = None
		self.path = None
		self.wire_type = self.rvt_sys.get_Parameter(
			BuiltInParameter.RBS_ELEC_CIRCUIT_WIRE_TYPE_PARAM).AsValueString()
		self.list_of_nets = None

		self.test_int = None

	def sort_by_distance(self, _unsorted):
		"""Sort families by nearest distance
		args:
			instances - list of instances
		return:
			sort_list - sorted list of instances
		"""

		for i in range(len(_unsorted) - 1):
			if i == 0:
				sorted_list = [x for x in _unsorted]
			else:
				sorted_part = sorted_list[:i]
				not_sorted_part = sorted_list[i:]
				start_inst = sorted_part[-1]
				distances = [self._get_distance(
					start_inst,
					check_inst)
					for check_inst in not_sorted_part]
				temp_list = list(zip(not_sorted_part, distances))
				temp_list.sort(key=operator.itemgetter(1))
				filtered_items = [x[0] for x in temp_list]
				sorted_list = sorted_part + filtered_items
		return sorted_list

	def _get_distance(self, inst_start, inst_to_check):
		start_pnt = self._find_connector_origin(inst_start)
		next_pnt = self._find_connector_origin(inst_to_check)
		distance = start_pnt.DistanceTo(next_pnt)
		return distance

	def _find_connector_origin(self, inst):
		el_system = self.rvt_sys
		el_sys_board = el_system.BaseEquipment
		con_set = inst.MEPModel.ConnectorManager.Connectors
		# outlist = list()
		# is it BaseEquipment?
		if el_sys_board.Id == inst.Id:
			# Same as C#: panel path starts at the family location, not a connector.
			location = inst.Location
			if location and hasattr(location, "Point"):
				return location.Point

		for connector in con_set:
			# filter out only not logical connectors
			# filter out connectors without references
			con_type = connector.ConnectorType
			type_is_logic = con_type == ConnectorType.Logical
			if not type_is_logic:
				ref_connectors = connector.AllRefs
				if ref_connectors:
					# OST_ElectricalCircuit.Id == -2008037
					owners = [
						x.Owner.Id
						for x in ref_connectors
						if x.Owner.Category.Id == ElementId(-2008037)]
				if el_system.Id in owners:
					# connector is found
					return connector.Origin
				else:
					continue
		return None

	def get_rout_names(self):
		"""Get name list of cable trays through which cables run
		"""
		# the list should be in correct ORDER at this point!
		# TO DO. Automatical ordering to be done later

		el_sys = self.rvt_sys
		import parameter_settings
		tray_net_str = parameter_settings.require(el_sys, parameter_settings.NET_ID).AsString()
		if not tray_net_str:
			return None

		# Names are separated by '-'. Trim, same as C# GetTrayIds.
		names = [part.strip() for part in tray_net_str.split("-")]
		names = [part for part in names if part]
		if not names:
			return None
		if self.is_reversed:
			names.reverse()
		return names

	def get_in_out(self, tray_net, start, end):
		"""
		For each graph it is necessery to find IN-OUT elements
		args:
			tray_net (TrayNet instance)
			start, end (XYZ) - end points
		return:
			start_tray, end_tray - IN, OUT instances
		"""

		tray_elems = tray_net.instances
		outlist = list()

		for check_point in [start, end]:
			min_distance = 1000000000
			for elem in tray_elems:
				pnts = cab_tray.TrayNet.get_connector_points(elem)
				for pnt in pnts:
					distance = check_point.DistanceTo(pnt)
					if distance < min_distance:
						min_distance = distance
						out_elem = elem
			outlist.append(out_elem)
		return outlist

	def find_trays_run(self, end_inst=None):
		"""Find raceway elements from the panel to end_inst, or to the second member."""
		el_system_start = self.rvt_members[0]
		el_start = self._find_connector_origin(el_system_start)
		if end_inst is None:
			end_inst = self.rvt_members[1]
		el_end = self._find_connector_origin(end_inst)

		# find a net in net list
		el_sys_nets = list()
		rout_names = self.get_rout_names()
		if not rout_names:
			self.run_along_trays = None
			return None
		for rout in rout_names:
			for net in self.list_of_nets:  # type: ignore
				if net.name == rout:
					el_sys_nets.append(net)

		# with cycle check all nets
		i = 0
		net_start = el_start
		outlist = [[] for i in range(len(el_sys_nets))]
		for i, net in enumerate(el_sys_nets):
			# 	# if it is not the last net - find nearest elem to next net
			# 	# in real life there is only one nearest point
			# 	# but unpredectable crazy situations are possible HERE!!!

			net = el_sys_nets[i]
			current_cell = outlist[i]
			if i != len(el_sys_nets) - 1:
				net_end = cab_tray.TrayNet.find_nearest_pnt(
					net, el_sys_nets[i + 1])
			else:
				net_end = el_end

			start_end = self.get_in_out(net, net_start, net_end)
			start, end = start_end[0], start_end[1]

			if start == end:
				# it is only one object in net
				current_cell.append(start.Id)
			else:
				# path need to be calculated using graph
				path = net.graph.find_shortest_path(start.Id, end.Id)
				if isinstance(path, list):
					current_cell.extend(path)
				else:
					current_cell.append(path)
			net_start = net_end

		self.run_by_net = []
		for cell in outlist:
			net_elems = []
			for item in cell:
				if isinstance(item, str):
					continue
				elem = doc.GetElement(item)
				if elem:
					net_elems.append(elem)
			self.run_by_net.append(net_elems)

		outlist = flatten_list(outlist)
		outlist = list(process_list(lambda x: doc.GetElement(x), outlist))
		self.run_along_trays = outlist

	def _device_point(self, inst):
		"""Circuit connector for a device. Panel uses the family location."""
		if inst is None:
			return None
		if self.rvt_board and inst.Id == self.rvt_board.Id:
			location = inst.Location
			if location and hasattr(location, "Point"):
				return location.Point
		origin = self._find_connector_origin(inst)
		if origin:
			return origin
		points = cab_tray.TrayNet.get_connector_points(inst)
		if points:
			return points[0]
		return None

	def _systems_for_devices(self, devices):
		systems = []
		board_point = self._device_point(self.rvt_members[0])
		systems.append([[board_point]])

		if self.run_by_net:
			for net_elems in self.run_by_net:
				net_points = [
					cab_tray.TrayNet.get_connector_points(elem)
					for elem in net_elems if elem]
				if net_points:
					systems.append(net_points)
		elif self.run_along_trays:
			systems.append([
				cab_tray.TrayNet.get_connector_points(elem)
				for elem in self.run_along_trays if elem])

		device_points = []
		for inst in devices:
			point = self._device_point(inst)
			if point:
				device_points.append([point])
		if device_points:
			systems.append(device_points)
		return systems

	def _path_length(self, points):
		if not points or len(points) < 2:
			return None
		total = 0.0
		for i in range(len(points) - 1):
			total += points[i].DistanceTo(points[i + 1])
		return total

	def _order_from_device(self, first_device):
		"""Board, chosen exit device, then nearest neighbor. Same as C# GetSortedElementsByFirstPoint."""
		ordered = [self.rvt_members[0], first_device]
		remaining = [
			inst for inst in self.rvt_members[1:]
			if inst and inst.Id != first_device.Id]
		while remaining:
			last = ordered[-1]
			nearest = None
			min_dist = None
			for candidate in remaining:
				dist = self._get_distance(last, candidate)
				if min_dist is None or dist < min_dist:
					min_dist = dist
					nearest = candidate
			if nearest is None:
				break
			ordered.append(nearest)
			remaining = [inst for inst in remaining if inst.Id != nearest.Id]
		return ordered

	def _choose_exit_device(self):
		"""Pick the device whose path through the nets is shortest, as C# GetPathPoints does."""
		devices = [inst for inst in self.rvt_members[1:] if inst]
		if not devices or not self.list_of_nets:
			return
		if len(devices) == 1:
			self.find_trays_run(devices[0])
			return

		finder = path_finder.PathFinder()
		best = None
		best_len = None
		best_by_net = None
		best_along = None
		for device in devices:
			try:
				self.find_trays_run(device)
			except:
				continue
			path = finder.build_path(self._systems_for_devices([device]))
			length = self._path_length(path)
			if length is None:
				continue
			if best_len is None or length < best_len:
				best_len = length
				best = device
				best_by_net = list(self.run_by_net or [])
				best_along = list(self.run_along_trays or [])

		if best is None:
			return
		self.run_by_net = best_by_net
		self.run_along_trays = best_along
		self.rvt_members = self._order_from_device(best)

	def create_new_path(self):
		# check if trays in parameter exist
		net_names_in_param = self.get_rout_names()
		if net_names_in_param and self.list_of_nets:
			net_names = [x.name for x in self.list_of_nets]
			for name in net_names_in_param:
				if name not in net_names:
					raise ValueError(
						"Tray not found \n check system name \"%s\""
						% parameter_settings.require(
							self.rvt_sys, parameter_settings.NET_ID).AsString())

		self._choose_exit_device()
		self.path = path_finder.PathFinder().build_path(
			self._systems_for_devices(self.rvt_members[1:]))
		return self.path

	def calculate_distance_between_points(self):
		if not self.path:
			return None

		calc_list = list()
		for i in range(len(self.path) - 2):
			# i = 150
			pnt_current = self.path[i]
			pnt_next = self.path[i + 1]
			calc_list.append(pnt_current.DistanceTo(pnt_next))
		return calc_list


global doc  # type: ignore
global list_of_nets  # type: ignore
