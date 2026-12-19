
"""Provide elements for script"""

__author__ = "IvaSerge"
__status__ = "Development"

# ================ system imports
import clr
import System

# ================ Revit imports
clr.AddReference('RevitAPI')
import Autodesk
from Autodesk.Revit.DB import *


class ElementProvider():

	@staticmethod
	def inst_by_cat_strparamvalue(_bic, _bip, _val, _isType):
		"""Get all family instances by category and parameter value

			args:
			_bic: BuiltInCategory.OST_xxx
			_bip: BuiltInParameter
			_val: Parameter value
			_isType: is Type or Instance

			return:
			list()[Autodesk.Revit.DB.FamilySymbol]
		"""
		if _isType:
			fnrvStr = FilterStringEquals()
			pvp = ParameterValueProvider(ElementId(int(_bip)))
			frule = FilterStringRule(pvp, fnrvStr, _val)
			filter = ElementParameterFilter(frule)
			elem = FilteredElementCollector(doc).\
				OfCategory(_bic).\
				WhereElementIsElementType().\
				WherePasses(filter).\
				ToElements()
		else:
			fnrvStr = FilterStringEquals()
			pvp = ParameterValueProvider(ElementId(int(_bip)))
			frule = FilterStringRule(pvp, fnrvStr, _val)
			filter = ElementParameterFilter(frule)
			elem = FilteredElementCollector(doc).\
				OfCategory(_bic).\
				WhereElementIsNotElementType().\
				WherePasses(filter).\
				ToElements()
		return elem

	@staticmethod
	def get_parval(elem, name):
		# type: (FamilyInstance, str) -> any
		"""Get parametr value

		args:
			elem - family instance or type
			name - parameter name
		return:
			value - parameter value
		"""

		value = None
		# custom parameter
		param = elem.LookupParameter(name)
		# check is it a BuiltIn parameter if not found
		if not param:
			param = elem.get_Parameter(ElementProvider.get_bip(name))

		# get paremeter Value if found
		try:
			storeType = param.StorageType
			# value = storeType
			if storeType == StorageType.String:
				value = param.AsString()
			elif storeType == StorageType.Integer:
				value = param.AsDouble()
			elif storeType == StorageType.Double:
				value = param.AsDouble()
			elif storeType == StorageType.ElementId:
				value = param.AsValueString()
		except:
			pass
		return value

	@staticmethod
	def get_bip(paramName):
		builtInParams = System.Enum.GetValues(BuiltInParameter)
		param = []
		for i in builtInParams:
			if i.ToString() == paramName:
				param.append(i)
				return i

	@staticmethod
	def path_change_disabled(electrical_system):
		import parameter_settings
		param = parameter_settings.require(electrical_system, parameter_settings.DISABLE_PATH_CHANGE)
		return param.AsInteger() == 1

	@staticmethod
	def split_net_names(param_text):
		if not param_text:
			return None
		names = [part.strip() for part in param_text.split("-")]
		names = [part for part in names if part]
		return names or None

	@staticmethod
	def get_all_systems():
		"""
		Get all systems, that connected to electrical boards
		"""

		# Get all systems in project
		not_filtered_systems = FilteredElementCollector(doc).\
			OfCategory(Autodesk.Revit.DB.BuiltInCategory.OST_ElectricalCircuit).\
			WhereElementIsNotElementType().\
			ToElements()
		# filter out not connected systems
		all_systems = [sys for sys in not_filtered_systems if sys.BaseEquipment]
		# data_systems = [sys for sys in all_systems if sys.SystemType == Autodesk.Revit.DB.Electrical.ElectricalSystemType.Data]

		# filter out systems with empty "Cable tray Id" and path not Custom
		import parameter_settings
		net_id = parameter_settings.NET_ID
		systems_with_Id = [sys for sys in all_systems
			if parameter_settings.require(sys, net_id).HasValue and
			parameter_settings.require(sys, net_id).AsString() != "NA" and
			not ElementProvider.path_change_disabled(sys)]

		# path_mode = Autodesk.Revit.DB.Electrical.ElectricalCircuitPathMode.Custom
		# systems_without_Id = [sys for sys in all_systems if
		# 	not(sys.LookupParameter("Cable Tray ID").HasValue) and sys.CircuitPathMode != path_mode]

		# return systems_without_Id + systems_with_Id
		return systems_with_Id

	@staticmethod
	def elsys_by_brd(_brd):
		# type: (FamilyInstance) -> list
		"""Get all systems of electrical board.

			args:
			_brd - electrical board FamilyInstance

			return list(0, 1) where:
			0 - main electrical circuit
			1 - list of connectet low circuits
		"""
		allsys = _brd.MEPModel.GetElectricalSystems()
		lowsys = _brd.MEPModel.GetAssignedElectricalSystems()

		# filter out non Power circuits
		allsys = [i for i in allsys
			if i.SystemType == Electrical.ElectricalSystemType.PowerCircuit]
		lowsys = [i for i in lowsys
			if i.SystemType == Electrical.ElectricalSystemType.PowerCircuit]

		if lowsys:
			lowsysId = [i.Id for i in lowsys]
			mainboardsysLst = [i for i in allsys if i.Id not in lowsysId]
			if len(mainboardsysLst) == 0:
				mainboardsys = None
			else:
				mainboardsys = mainboardsysLst[0]
			lowsys = [i for i in allsys if i.Id in lowsysId]
			lowsys.sort(key=lambda x: x.StartSlot)
			return mainboardsys, lowsys
		else:
			return [i for i in allsys][0], None

	@staticmethod
	def get_sys_by_selection(sel_obj=None):
		"""
		Get system by selected object
		"""
		el_sys_list = list()
		if not sel_obj:
			# get system by selected object
			sel = uidoc.Selection.PickObject(  # type: ignore
				Autodesk.Revit.UI.Selection.ObjectType.Element, "")
			sel_obj = doc.GetElement(sel.ElementId)  # type: ignore
			# check if selection is electrical board
			# OST_ElectricalEquipment.Id == -2001040

		el_sys_list = [x for x in sel_obj.MEPModel.GetElectricalSystems()
			if all([
				x.BaseEquipment,
				x.CircuitType == Autodesk.Revit.DB.Electrical.CircuitType.Circuit,
			]
		)]

		import parameter_settings
		net_id = parameter_settings.NET_ID
		el_sys_list = [x for x in el_sys_list
			if parameter_settings.require(x, net_id).AsString() != "NA" and
			not ElementProvider.path_change_disabled(x)]

		return el_sys_list

	@staticmethod
	def get_all_tray_names():
		"""
		Get the list of all tray IDs in the project
		"""
		import cab_tray
		all_trays = cab_tray.collect_net_instances()

		import parameter_settings
		net_id = parameter_settings.NET_ID
		tray_names = set([
			parameter_settings.require(x, net_id).AsString()
			for x in all_trays
			if parameter_settings.require(x, net_id).AsString()])

		# tray_names = [name for name in tray_names if "IT" in name]
		return tray_names

	@staticmethod
	def get_tray_names_by_system(_sys):
		"""
		Get the list of trays in system by selection
		"""
		import parameter_settings
		param_as_text = parameter_settings.require(_sys, parameter_settings.NET_ID).AsString()
		return ElementProvider.split_net_names(param_as_text)

	@staticmethod
	def get_obj_by_selection():
		"""
		Get any object by selection
		"""
		sel = uidoc.Selection.PickObject(  # type: ignore
			Autodesk.Revit.UI.Selection.ObjectType.Element, "")
		sel_obj = doc.GetElement(sel.ElementId)  # type: ignore
		# check if selection is electrical board
		# OST_ElectricalEquipment.Id == -2001040
		return sel_obj

	@staticmethod
	def get_trays_by_id(_cabletray_ID):
		"""
		Get trays in model by "Cable Tray ID" parameter
		"""
		import cab_tray
		return cab_tray.instances_by_net_name(_cabletray_ID)


global doc
global uidoc
