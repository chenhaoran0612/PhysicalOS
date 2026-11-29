"""A way around what stands on the floor (issue #96).

The simulated base used to walk straight at its goal, so in a place with shelves, walls and furniture
every goal behind something failed. Here the floor is a grid; every cell too close to an object for the
robot to stand in is closed; A* finds the shortest way through the open cells and the way is then pulled
straight wherever nothing is in between.

What it is not: no map is built from sensors, nothing is learned while walking, and an object that moves
after the way was planned is not planned around. It says nothing about how a real robot navigates.

Pure geometry on numpy arrays; the caller gives the outlines (``mujoco_build.World.obstacles``).
"""
import heapq
import math
from collections import deque

import numpy as np

CELL_M = 0.1                # the grid's cell on a floor small enough for it
MAX_CELLS = 250_000         # a larger floor gets a coarser grid (100 m × 100 m: 0.2 m)
FREE_REACH_M = 1.5          # a start or goal in a closed cell is moved at most this far to an open one
DIAGONAL = math.sqrt(2.0)


def hull(points):
    """The convex outline of 2D points, counter-clockwise (monotone chain). Fewer than three: a line or a point."""
    points = sorted({(round(float(x), 6), round(float(y), 6)) for x, y in points})
    if len(points) < 3:
        return points

    def half(sequence):
        out = []
        for p in sequence:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 1e-12:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(points) + half(reversed(points))


class Grid:
    """The floor ``[-fx, fx] × [-fy, fy]`` as cells; ``closed[row, column]`` is where the robot's centre cannot be."""

    def __init__(self, floor, cell=CELL_M):
        fx, fy = float(floor[0]), float(floor[1])
        self.cell = max(float(cell), math.sqrt(4.0 * fx * fy / MAX_CELLS))
        self.x0, self.y0 = -fx, -fy
        self.columns = max(1, int(math.ceil(2.0 * fx / self.cell)))
        self.rows = max(1, int(math.ceil(2.0 * fy / self.cell)))
        self.closed = np.zeros((self.rows, self.columns), dtype=bool)

    def index(self, x, y):
        column = int(math.floor((x - self.x0) / self.cell))
        row = int(math.floor((y - self.y0) / self.cell))
        return min(max(row, 0), self.rows - 1), min(max(column, 0), self.columns - 1)

    def centre(self, row, column):
        return self.x0 + (column + 0.5) * self.cell, self.y0 + (row + 0.5) * self.cell

    def close(self, outline, radius):
        """Close every cell whose centre is within ``radius`` of the convex ``outline`` (corners are kept square:
        a little more is closed there than a circle would, never less)."""
        outline = hull(outline)
        if not outline:
            return
        radius = max(float(radius), 0.75 * self.cell)      # on a coarse grid a thin wall still closes a full line of cells
        xs, ys = [p[0] for p in outline], [p[1] for p in outline]
        if len(outline) < 3:                       # a sheet seen edge-on: its bounding box
            outline = [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]
        row_a, column_a = self.index(min(xs) - radius, min(ys) - radius)
        row_b, column_b = self.index(max(xs) + radius, max(ys) + radius)
        x = self.x0 + (np.arange(column_a, column_b + 1) + 0.5) * self.cell
        y = self.y0 + (np.arange(row_a, row_b + 1) + 0.5) * self.cell
        gx, gy = np.meshgrid(x, y)
        outside = np.full(gx.shape, -np.inf)
        degenerate = True
        for (ax, ay), (bx, by) in zip(outline, outline[1:] + outline[:1]):
            ex, ey = bx - ax, by - ay
            length = math.hypot(ex, ey)
            if length < 1e-9:
                continue
            degenerate = False
            outside = np.maximum(outside, ((gx - ax) * ey - (gy - ay) * ex) / length)      # > 0: beyond this edge
        if degenerate:
            outside = np.hypot(gx - xs[0], gy - ys[0])
        self.closed[row_a:row_b + 1, column_a:column_b + 1] |= outside <= radius

    # ------------------------------------------------------------ search
    def _open_near(self, row, column, among=None):
        """The open cell nearest to a closed one, within FREE_REACH_M; ``None`` when there is none. ``among``: only
        the cells this mask marks (the ones a way leads to)."""
        wanted = ~self.closed if among is None else among
        if wanted[row, column]:
            return row, column
        reach = int(math.ceil(FREE_REACH_M / self.cell))
        a, b = max(0, row - reach), max(0, column - reach)
        rows, columns = np.nonzero(wanted[a:row + reach + 1, b:column + reach + 1])
        if not len(rows):
            return None
        distance = np.hypot(rows + a - row, columns + b - column)
        best = int(np.argmin(distance))
        if distance[best] * self.cell > FREE_REACH_M:
            return None
        return int(rows[best] + a), int(columns[best] + b)

    def clear(self, a, b):
        """Whether the straight line between two points only crosses open cells."""
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(math.ceil(length / (self.cell * 0.4))))
        t = np.linspace(0.0, 1.0, steps + 1)
        columns = np.clip(np.floor((a[0] + (b[0] - a[0]) * t - self.x0) / self.cell).astype(int), 0, self.columns - 1)
        rows = np.clip(np.floor((a[1] + (b[1] - a[1]) * t - self.y0) / self.cell).astype(int), 0, self.rows - 1)
        return not bool(self.closed[rows, columns].any())

    def _cells(self, start, goal):
        """A*: the cells from ``start`` to ``goal`` (eight neighbours, no squeezing between two closed corners)."""
        columns, total = self.columns, self.rows * self.columns
        closed = self.closed.ravel().tolist()
        first, last = start[0] * columns + start[1], goal[0] * columns + goal[1]
        goal_row, goal_column = goal
        cost = {first: 0.0}
        came = {}
        queue = [(0.0, first)]
        done = set()
        while queue:
            _estimate, cell = heapq.heappop(queue)
            if cell == last:
                found = [cell]
                while cell in came:
                    cell = came[cell]
                    found.append(cell)
                return [divmod(c, columns) for c in reversed(found)]
            if cell in done:
                continue
            done.add(cell)
            row, column = divmod(cell, columns)
            here = cost[cell]
            for d_row, d_column in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                n_row, n_column = row + d_row, column + d_column
                if n_column < 0 or n_column >= columns or n_row < 0:
                    continue
                neighbour = n_row * columns + n_column
                if neighbour >= total or closed[neighbour] or neighbour in done:
                    continue
                if d_row and d_column and (closed[row * columns + n_column] or closed[n_row * columns + column]):
                    continue
                step = here + (DIAGONAL if d_row and d_column else 1.0)
                if step < cost.get(neighbour, math.inf):
                    cost[neighbour] = step
                    came[neighbour] = cell
                    d_r, d_c = abs(n_row - goal_row), abs(n_column - goal_column)
                    heapq.heappush(queue, (step + max(d_r, d_c) + (DIAGONAL - 1.0) * min(d_r, d_c), neighbour))
        return None

    def reach(self, start):
        """``(cell, mask)``: the open cell the way from ``start`` begins in, and every cell a way leads to from
        there; ``None`` when ``start`` is shut in. One pass over the floor, whatever the number of goals."""
        first = self._open_near(*self.index(*start))
        if first is None:
            return None
        rows, columns = self.rows, self.columns
        closed = self.closed.ravel().tolist()
        seen = bytearray(rows * columns)
        begin = first[0] * columns + first[1]
        seen[begin] = 1
        queue = deque([begin])
        while queue:                               # four neighbours: the same cells the eight-neighbour search reaches
            cell = queue.popleft()
            column = cell % columns
            for neighbour in (cell - columns, cell + columns, cell - 1 if column else -1, cell + 1 if column < columns - 1 else -1):
                if 0 <= neighbour < rows * columns and not seen[neighbour] and not closed[neighbour]:
                    seen[neighbour] = 1
                    queue.append(neighbour)
        return first, np.frombuffer(bytes(seen), dtype=np.uint8).reshape(rows, columns).astype(bool)

    def leads_to(self, reached, goal):
        """The cell the way to ``goal`` ends in: ``goal``'s own, or the nearest one within FREE_REACH_M that a way
        leads to; ``None`` when there is none."""
        row, column = self.index(*goal)
        if not self.closed[row, column]:           # a spot the robot can stand on: a way leads to it, or it is shut off
            return (row, column) if reached[1][row, column] else None
        return self._open_near(row, column, among=reached[1])

    def route(self, start, goal, reached=None):
        """Points to walk through from ``start`` to ``goal`` (the last one is ``goal`` itself, the first is not
        ``start``); ``None`` when no way is open. A start or goal that is itself too close to something is joined
        to the nearest open cell: the robot may be standing next to its charger, a place may be beside a table."""
        if self.clear(start, goal):
            return [tuple(goal)]
        reached = reached or self.reach(start)
        last = reached and self.leads_to(reached, goal)
        if not last:
            return None
        first = reached[0]
        cells = self._cells(first, last)
        if cells is None:
            return None
        points = [tuple(start)] + [self.centre(*cell) for cell in cells] + [tuple(goal)]
        kept, at = [], 0
        while at < len(points) - 1:                # pull the way straight: on from each point while the next is in sight
            ahead = at + 1
            while ahead < len(points) - 1 and self.clear(points[at], points[ahead + 1]):
                ahead += 1
            kept.append(points[ahead])
            at = ahead
        return kept


def length(start, points):
    total, at = 0.0, start
    for point in points:
        total += math.hypot(point[0] - at[0], point[1] - at[1])
        at = point
    return total
