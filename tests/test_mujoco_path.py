"""Issue #96: the way around what stands on the floor (brainos/mujoco_path.py). Geometry only; needs numpy."""
import importlib.util
import math
import unittest

HAVE_NUMPY = importlib.util.find_spec('numpy') is not None


def box(x, y, width, depth):
    return [[x - width / 2, y - depth / 2], [x + width / 2, y - depth / 2], [x + width / 2, y + depth / 2], [x - width / 2, y + depth / 2]]


@unittest.skipUnless(HAVE_NUMPY, 'needs numpy')
class Route(unittest.TestCase):
    def grid(self, outlines, radius=0.3, floor=(6, 6)):
        from brainos import mujoco_path
        grid = mujoco_path.Grid(floor)
        for outline in outlines:
            grid.close(outline, radius)
        return grid

    def test_nothing_in_between_is_one_straight_stretch(self):
        self.assertEqual(self.grid([box(0, 3, 1, 1)]).route((-2, 0), (2, 0)), [(2, 0)])

    def test_the_way_goes_past_the_end_of_a_wall_and_keeps_its_distance(self):
        from brainos import mujoco_path
        wall = box(1.5, 0, 0.1, 3)
        points = self.grid([wall]).route((0, 0), (3, 0))
        self.assertEqual(points[-1], (3, 0))
        self.assertLessEqual(len(points), 5)                          # pulled straight, not a staircase of cells
        self.assertLess(mujoco_path.length((0, 0), points), 5.6)      # the shortest way round is about 4.9 m
        at = (0.0, 0.0)
        for point in points:                                          # every stretch stays 0.3 m (less a cell) off the wall
            for step in range(51):
                x, y = at[0] + (point[0] - at[0]) * step / 50, at[1] + (point[1] - at[1]) * step / 50
                outside = max(abs(x - 1.5) - 0.05, abs(y) - 1.5)
                self.assertGreater(outside, 0.3 - 0.15, (x, y))
            at = point

    def test_a_wall_from_edge_to_edge_leaves_no_way(self):
        self.assertIsNone(self.grid([box(1.5, 0, 0.1, 12)]).route((0, 0), (3, 0)))

    def test_a_gap_narrower_than_the_robot_is_not_a_way_and_a_wider_one_is(self):
        halves = lambda gap: [box(1.5, -3 - gap / 2, 0.1, 6), box(1.5, 3 + gap / 2, 0.1, 6)]      # noqa: E731
        self.assertIsNone(self.grid(halves(0.4)).route((0, 2), (3, 2)))
        self.assertIsNotNone(self.grid(halves(1.0)).route((0, 2), (3, 2)))

    def test_a_start_or_goal_too_close_to_something_is_joined_to_the_nearest_free_spot(self):
        table = box(3, 0.6, 1, 1)                                     # the goal is 0.1 m from the table's edge
        points = self.grid([box(1.5, 0, 0.1, 3), table]).route((0, 0), (3, 0))
        self.assertEqual(points[-1], (3, 0))
        self.assertIsNone(self.grid([box(3, 0, 5, 5)]).route((-2, 0), (3, 0)))          # deep inside something: no

    def test_a_turned_shape_closes_what_it_covers_and_not_its_bounding_square(self):
        grid = self.grid([[[0, -1], [1, 0], [0, 1], [-1, 0]]], radius=0.1)             # a square standing on a corner
        self.assertTrue(grid.closed[grid.index(0.0, 0.0)])
        self.assertTrue(grid.closed[grid.index(0.45, 0.45)])
        self.assertFalse(grid.closed[grid.index(0.85, 0.85)])
        self.assertFalse(grid.closed[grid.index(-0.85, 0.85)])

    def test_a_large_floor_gets_a_coarser_grid_and_is_still_planned(self):
        from brainos import mujoco_path
        grid = self.grid([box(0, 0, 0.3, 80)], radius=0.4, floor=(50, 50))
        self.assertLessEqual(grid.rows * grid.columns, mujoco_path.MAX_CELLS + grid.rows + grid.columns)
        self.assertAlmostEqual(grid.cell, 0.2, delta=0.001)
        points = grid.route((-20, 0), (20, 0))
        way = mujoco_path.length((-20, 0), points)
        self.assertGreater(way, 2 * math.hypot(20, 40) - 1)
        self.assertLess(way, 2 * math.hypot(20, 40) + 4)              # pulled straight on the coarse grid too

    def test_a_thin_wall_closes_a_full_line_of_cells_on_a_coarse_grid(self):
        grid = self.grid([[[-50, -49.9], [50, 50.1], [50, 50.11], [-50, -49.89]]], radius=0.05, floor=(50, 50))     # a slanted sheet
        self.assertIsNone(grid.route((-20, 20), (20, -20)))

    def test_every_place_is_answered_from_one_pass_over_the_floor(self):
        import time
        pen = [box(30, 30, 10, 0.3), box(30, 20, 10, 0.3), box(25, 25, 0.3, 10), box(35, 25, 0.3, 10)]
        grid = self.grid(pen, radius=0.4, floor=(50, 50))
        started = time.monotonic()
        reached = grid.reach((0, 0))
        inside = [grid.leads_to(reached, (30 + dx, 25 + dy)) for dx in range(-2, 3) for dy in range(-2, 3)]
        outside = [grid.leads_to(reached, (x, -40)) for x in range(-40, 41, 4)]
        self.assertLess(time.monotonic() - started, 20)               # 46 places on the largest floor; a search each took minutes
        self.assertEqual(inside, [None] * 25)
        self.assertTrue(all(outside))
        self.assertIsNone(grid.route((0, 0), (30, 25), reached))
        self.assertIsNone(self.grid([box(0, 0, 4, 4)]).reach((0, 0)))                  # shut in

    def test_the_end_of_the_way_is_on_the_side_a_way_leads_to(self):
        """The goal is against a wall from edge to edge, 0.05 m on the near side: the free spot nearest to it may be
        behind the wall, and the way must not end there."""
        grid = self.grid([box(2, 0, 0.1, 12), box(1, 0, 0.1, 3)])
        points = grid.route((0, 0), (1.9, 0))
        self.assertIsNotNone(points)
        self.assertTrue(all(x < 2 for x, _y in points))


if __name__ == '__main__':
    unittest.main()
