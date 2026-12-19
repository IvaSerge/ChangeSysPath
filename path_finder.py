"""Path post-processing. Same rules as ChangeSysPath PathFinder in C#."""

import math

from Autodesk.Revit.DB import XYZ


MIN_DISTANCE = 0.0033
POINT_EQUALITY = 0.01
COLLINEAR_TOLERANCE = 0.01
EPSILON = 0.0001


class LineVector(object):
	"""3D foot of the perpendicular. Not clamped to the segment, same as C# Vector."""

	def __init__(self, start, end):
		self.start = start
		self.end = end
		self.coord = XYZ(end.X - start.X, end.Y - start.Y, end.Z - start.Z)
		self.direction = XYZ.BasisX.AngleTo(self.coord)

	def altitude_foot(self, point):
		if point is None:
			return None
		ab = self.coord
		ab_len_sq = ab.DotProduct(ab)
		if ab_len_sq < EPSILON * EPSILON:
			return None
		angle_to_z = abs(XYZ.BasisZ.AngleTo(ab))
		if abs(angle_to_z) < EPSILON or abs(angle_to_z - math.pi) < EPSILON:
			return XYZ(self.start.X, self.start.Y, point.Z)
		ac = XYZ(point.X - self.start.X, point.Y - self.start.Y, point.Z - self.start.Z)
		t = ac.DotProduct(ab) / ab_len_sq
		return XYZ(
			self.start.X + t * ab.X,
			self.start.Y + t * ab.Y,
			self.start.Z + t * ab.Z)


def _point_key(point):
	return (
		int(point.X / POINT_EQUALITY),
		int(point.Y / POINT_EQUALITY),
		int(point.Z / POINT_EQUALITY))


def _points_close(a, b):
	if a is None or b is None:
		return False
	return a.DistanceTo(b) < POINT_EQUALITY


def _sort_by_start(start_point, line_points):
	if not line_points or start_point is None:
		return None
	return sorted(line_points, key=lambda point: point.DistanceTo(start_point))


def _last_point(lines):
	if not lines:
		return None
	last_line = lines[-1]
	if not last_line:
		return None
	return last_line[-1]


def _first_point(lines, from_point):
	if not lines:
		return None
	first_line = lines[0]
	if len(first_line) == 1:
		return first_line[0]
	sorted_line = _sort_by_start(from_point, first_line)
	return sorted_line[0]


class PathFinder(object):
	def build_path(self, systems_list):
		"""
		systems_list: [system, system, ...]
		system: [element, element, ...]
		element: [XYZ] point or [XYZ, XYZ] line.
		Connections are built between systems. Z diagonals are split. Collinear points are removed.
		"""
		if not systems_list or not systems_list[0] or not systems_list[0][0]:
			return []

		global_lines = []
		check_point = systems_list[0][0][0]
		system_count = len(systems_list)

		for i in range(1, system_count):
			current_system = systems_list[i]
			next_system = systems_list[i + 1] if i < system_count - 1 else None

			connection = self._connect_systems(check_point, current_system, next_system)
			if connection:
				global_lines.extend(connection)
				check_point = _last_point(global_lines)

			for element in current_system[1:]:
				new_lines = self._process_inside(check_point, element)
				if not new_lines:
					continue
				for line in new_lines:
					if not self._line_exists(global_lines, line):
						global_lines.append(line)
				check_point = _last_point(global_lines)

			if next_system and global_lines:
				global_lines[-1] = self._check_system_end(global_lines[-1], next_system)
				check_point = _last_point(global_lines)

		ordered = []
		seen = set()
		for line in global_lines:
			for point in line:
				key = _point_key(point)
				if key not in seen:
					seen.add(key)
					ordered.append(point)

		return self._optimize_points(ordered)

	def _process_inside(self, check_point, element):
		if not element or check_point is None:
			return []
		if len(element) == 1:
			return self._line_by_points(check_point, element[0]) or []

		sorted_line = _sort_by_start(check_point, element)
		lines = []
		connection = self._line_by_points(check_point, sorted_line[0])
		if connection:
			lines.extend(connection)
			updated_start = _last_point(connection)
		else:
			updated_start = check_point
		segment = self._line_by_points(updated_start, sorted_line[1])
		if segment:
			lines.extend(segment)
		return lines

	def _connect_systems(self, start_point, current_system, next_system):
		if not current_system or start_point is None:
			return []
		first = current_system[0]
		if len(first) == 1:
			return self._line_by_points(start_point, first[0]) or []
		if len(first) < 2:
			return []

		foot = LineVector(first[0], first[1]).altitude_foot(start_point)
		if foot is None:
			sorted_line = _sort_by_start(start_point, first)
			if not sorted_line:
				return []
			return self._connection_lines(start_point, sorted_line[0], sorted_line[1])

		if len(current_system) > 1:
			next_element = current_system[1]
			if len(next_element) == 1:
				next_point = next_element[0]
			else:
				next_point = _sort_by_start(foot, next_element)[0]
		else:
			next_point = _first_point(next_system, foot)

		sorted_line = _sort_by_start(next_point, first)
		if foot.DistanceTo(sorted_line[0]) < MIN_DISTANCE:
			return []
		return self._connection_lines(start_point, foot, sorted_line[0])

	def _connection_lines(self, start_point, line_start, line_end):
		lines = []
		first = self._line_by_points(start_point, line_start)
		if first:
			lines.extend(first)
		elif start_point.Z != line_end.Z:
			return [[start_point, XYZ(start_point.X, start_point.Y, line_end.Z)]]

		target = self._line_by_points(line_start, line_end)
		if target:
			lines.extend(target)
		return lines

	def _check_system_end(self, last_line, next_system):
		if not last_line or len(last_line) < 2:
			return last_line
		next_point = _first_point(next_system, last_line[-1])
		if next_point is None:
			return last_line
		foot = LineVector(last_line[0], last_line[1]).altitude_foot(next_point)
		if foot is None:
			return last_line
		return [last_line[0], foot]

	def _line_by_points(self, start_point, end_point):
		if start_point is None or end_point is None:
			return None
		distance = start_point.DistanceTo(end_point)
		distance_ok = distance > 0.01
		level_changed = start_point.Z != end_point.Z
		is_above = start_point.X == end_point.X and start_point.Y == end_point.Y

		if distance_ok and not level_changed:
			return [[start_point, end_point]]
		if not distance_ok and not level_changed:
			return None
		if level_changed and is_above and distance_ok:
			return [[start_point, end_point]]
		if level_changed and is_above and not distance_ok:
			return None
		if level_changed and not is_above and not distance_ok:
			return None
		if level_changed and not is_above and distance_ok:
			new_point = XYZ(end_point.X, end_point.Y, start_point.Z)
			dist_start = start_point.DistanceTo(new_point)
			dist_end = new_point.DistanceTo(end_point)
			if dist_start > 0.01 and dist_end > 0.01:
				return [[start_point, new_point], [new_point, end_point]]
			if dist_start < 0.01 and dist_end < 0.01:
				return None
			if dist_start > 0.01 and dist_end < 0.01:
				return [[start_point, new_point]]
			if dist_start < 0.01 and dist_end > 0.01:
				return [[start_point, XYZ(start_point.X, start_point.Y, end_point.Z)]]
		return None

	def _line_exists(self, lines, candidate):
		if len(candidate) < 2:
			return False
		for existing in lines:
			if len(existing) < 2:
				continue
			same = _points_close(existing[0], candidate[0]) and _points_close(existing[1], candidate[1])
			flipped = _points_close(existing[0], candidate[1]) and _points_close(existing[1], candidate[0])
			if same or flipped:
				return True
		return False

	def _optimize_points(self, points):
		if not points or len(points) < 3:
			return list(points or [])
		current = list(points)
		removed = True
		while removed and len(current) >= 3:
			removed = False
			keep = [True] * len(current)
			for i in range(len(current) - 2):
				start_point = current[i]
				check_point = current[i + 1]
				end_point = current[i + 2]
				line = LineVector(start_point, end_point)
				same_plane = start_point.Z == end_point.Z
				is_vertical = abs(line.direction - (math.pi / 2.0)) < 0.0001
				if not same_plane and not is_vertical:
					continue
				foot = line.altitude_foot(check_point)
				if foot is not None and check_point.DistanceTo(foot) < COLLINEAR_TOLERANCE:
					keep[i + 1] = False
					removed = True
			if removed:
				current = [current[i] for i in range(len(current)) if keep[i]]
		return current
