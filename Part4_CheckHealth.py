# ================ system imports
from tokenize import Double
from winsound import Beep
import clr

import sys
# sys.path.append(r"C:\Program Files\Dynamo 0.8")
pyt_path = r'C:\Program Files (x86)\IronPython 2.7\Lib'
sys.path.append(pyt_path)
dir_path = IN[0].DirectoryName  # type: ignore
file_points = dir_path + r"\database_points.csv"
file_trays = dir_path + r"\database_trays.csv"
file_errors = dir_path + r"\database_errorlist.csv"
file_report = dir_path + r"\database_report.csv"


sys.path.append(dir_path)

import System
from System import Array
from System.Collections.Generic import *
from System import Console

# ================ Revit imports
clr.AddReference('RevitAPIUI')
from Autodesk.Revit.UI import *

clr.AddReference('RevitAPI')
import Autodesk
from Autodesk.Revit.DB import *

clr.AddReference("RevitServices")
import RevitServices
from RevitServices.Persistence import DocumentManager
from RevitServices.Transactions import TransactionManager

# ================ Python imports
import operator
from operator import itemgetter, attrgetter
import itertools
import time
import importlib

# ================ local imports
import el_sys
importlib.reload(el_sys)
from el_sys import ElSys

import cab_tray
importlib.reload(cab_tray)

import graph
importlib.reload(graph)

import vector
importlib.reload(graph)

import calc_cab_tray
importlib.reload(calc_cab_tray)

import cable_catalogue
importlib.reload(cable_catalogue)

import parameter_settings
importlib.reload(parameter_settings)

import element_provider
importlib.reload(element_provider)
from element_provider import ElementProvider

import tray_catalogue
importlib.reload(tray_catalogue)

import checkModel
importlib.reload(checkModel)

# ================ GLOBAL VARIABLES
uiapp = DocumentManager.Instance.CurrentUIApplication
uidoc = DocumentManager.Instance.CurrentUIApplication.ActiveUIDocument
app = uiapp.Application

global doc  # type: ignore
doc = DocumentManager.Instance.CurrentDBDocument
cab_tray.doc = doc
el_sys.doc = doc
graph.doc = doc
calc_cab_tray.doc = doc
element_provider.doc = doc
element_provider.uidoc = uidoc
parameter_settings.ensure_in_project(doc)

reload = IN[1]  # type: ignore[reportUndefinedVariable]
calc_all = True  # type: ignore
param_reverse = False  # type: ignore

# get all raceway ids, including conduits
net_names = ElementProvider.get_all_tray_names()
found_names = set()
inst_in_model_id = []

for net_name in net_names:
	if "-" in net_name:
		error_text = "\nNet contains '-' symbol for Cable Tray: %s\n" % net_name
		with open(file_errors, "a") as f_out:
			f_out.write(error_text)
		continue
	try:
		tray_net = cab_tray.TrayNet(net_name)
	except ValueError as net_error:
		error_text = "\nCan't create net: " + net_name + ". " + str(net_error) + "\n"
		with open(file_errors, "a") as f_out:
						f_out.write(error_text)
		continue
	found_names.add(net_name)

	inst_in_net = tray_net.instances
	inst_in_net_IDs = [i.Id for i in inst_in_net]

	# check if there dublicates of the systems
	inst_in_model = ElementProvider.get_trays_by_id(net_name)
	inst_in_model_id = [i.Id.ToString() for i in inst_in_model if i.Id not in inst_in_net_IDs]
	if inst_in_model_id:
		ids_strings = ",".join(inst_in_model_id)
		error_text = "\nDuplicate of net found: " + net_name + "; Check IDs:" + ids_strings + "\n"
		with open(file_errors, "a") as f_out:
			f_out.write(error_text)
		break

	# check if one net system contains elements with other tray IDs
	inst_net_ids = [
		parameter_settings.require(i, parameter_settings.NET_ID).AsString()
		for i in inst_in_net]
	inst_net_ids = set(inst_net_ids)
	inst_net_ids = [i for i in inst_net_ids if i]
	if len(inst_net_ids) != 1:
		error_text = "\nNet has multy names: " + net_name + "\n"
		with open(file_errors, "a") as f_out:
			f_out.write(error_text)

# Circuits whose Cable Tray ID names a net that was not built.
for el_system in ElementProvider.get_all_systems():
	if ElementProvider.path_change_disabled(el_system):
		continue
	tray_names = ElementProvider.get_tray_names_by_system(el_system)
	if not tray_names:
		continue
	for tray_name in tray_names:
		if tray_name == "NA":
			continue
		if tray_name not in found_names:
			error_text = "\nNet not found. Check Net name: %s in circuit: %s\n" % (
				tray_name, el_system.Id.ToString())
			with open(file_errors, "a") as f_out:
				f_out.write(error_text)

# sort data in result file
checkModel.sortData(file_errors)

OUT = inst_in_model_id
