
"""Cable tray fuctions."""

__author__ = "IvaSerge"
__email__ = "ivaserge@ukr.net"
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
from collections import defaultdict


class Graph():
	def __init__(self, nodes):
		"""
		self.edges is a dict of all possible next nodes
		e.g. {'X': ['A', 'B', 'C', 'E'], ...}
		self.weights has all the weights between two nodes,
		with the two nodes as a tuple as the key
		e.g. {('X', 'A'): 7, ('X', 'B'): 2, ...}
		"""
		self.edges = defaultdict(list)
		self.weights = {}
		self.add_edges(nodes)

	def add_edges(self, nodes):
		for nod in nodes:
			self.add_edge(nod[0], nod[1], 1)

	def add_edge(self, from_node, to_node, weight):
		# Note: assumes edges are bi-directional
		self.edges[from_node].append(to_node)
		self.weights[(from_node, to_node)] = weight

	def find_shortest_path(self, initial, end):
		"""Shortest path by edge count. All stored weights are 1, so BFS replaces Dijkstra."""
		if initial == end:
			return [initial]

		previous = {initial: None}
		visited = set([initial])
		queue = collections.deque([initial])

		while queue:
			current_node = queue.popleft()
			if current_node == end:
				break

			for next_node in self.edges.get(current_node, []):
				if next_node not in visited:
					visited.add(next_node)
					previous[next_node] = current_node
					queue.append(next_node)

		if end not in previous:
			return "Route Not Possible"

		path = []
		current = end
		while current is not None:
			path.append(current)
			current = previous[current]
		path.reverse()
		return path

	def dijsktra(self, initial, end):
		# Old name. Call sites can move to find_shortest_path.
		return self.find_shortest_path(initial, end)


global doc
