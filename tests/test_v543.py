"""v5.43 regression tests: the arrow cursor must come back after a resize.

The box used to keep the resize cursor forever when the pointer ended the
drag outside the box, and plain hover never refreshed it at all.
"""
import inspect
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QWidget

import desktop_groups
from desktop_groups import GroupBox


class CursorFixSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box_init = inspect.getsource(GroupBox.__init__)
        cls.cell_init = inspect.getsource(desktop_groups._Cell.__init__)
        cls.move = inspect.getsource(GroupBox.mouseMoveEvent)
        cls.release = inspect.getsource(GroupBox.mouseReleaseEvent)
        cls.press = inspect.getsource(GroupBox.mousePressEvent)
        cls.update = inspect.getsource(GroupBox._update_cursor)
        cls.end_grab = inspect.getsource(GroupBox._end_mouse_grab)

    def test_mouse_tracking_is_enabled(self):
        self.assertIn("self.setMouseTracking(True)", self.box_init)
        self.assertIn("self.body.setMouseTracking(True)", self.box_init)
        self.assertIn("self.setMouseTracking(True)", self.cell_init)

    def test_grab_is_taken_and_released(self):
        self.assertIn("self._grab_mouse()", self.press)
        self.assertIn("self._end_mouse_grab()", self.release)
        self.assertIn("self.releaseMouse()", self.end_grab)

    def test_cursor_logic_is_centralised(self):
        self.assertIn("self._update_cursor(pos, edge)", self.move)
        self.assertIn("self._update_cursor(pos)", self.move)
        self.assertIn("_update_cursor", self.release)
        self.assertNotIn("self.unsetCursor()", self.release)
        self.assertIn("self.unsetCursor()", self.update)

    def test_cursor_mapping(self):
        for shape in ("PointingHandCursor", "SizeHorCursor", "SizeVerCursor",
                      "SizeBDiagCursor", "SizeFDiagCursor", "SizeAllCursor"):
            self.assertIn(shape, self.update)

    def test_outside_point_clears_cursor(self):
        self.assertIn("QRect(0, 0, self.width(), self.height()).contains(pos)",
                      self.update)

    def test_close_releases_grab(self):
        self.assertIn("self._end_mouse_grab()", inspect.getsource(GroupBox.close))


class CursorBehaviourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_box(self):
        box = GroupBox.__new__(GroupBox)
        QWidget.__init__(box)
        box._rolled = False
        box.roll = QWidget(box)
        box.gear = QWidget(box)
        return box

    def test_body_ends_up_with_arrow(self):
        box = self.make_box()
        box.setCursor(Qt.CursorShape.SizeVerCursor)
        box._update_cursor(QPoint(box.width() // 2, box.height() // 2))
        self.assertEqual(box.cursor().shape(), Qt.CursorShape.ArrowCursor)

    def test_edge_still_shows_resize_cursor(self):
        box = self.make_box()
        box._update_cursor(QPoint(box.width() // 2, box.height() - 2))
        self.assertEqual(box.cursor().shape(), Qt.CursorShape.SizeVerCursor)

    def test_point_outside_never_keeps_resize_cursor(self):
        box = self.make_box()
        box.setCursor(Qt.CursorShape.SizeFDiagCursor)
        box._update_cursor(QPoint(-5, -5))
        self.assertEqual(box.cursor().shape(), Qt.CursorShape.ArrowCursor)

    def test_known_edge_wins_over_position(self):
        box = self.make_box()
        box._update_cursor(QPoint(box.width() // 2, box.height() // 2), "r")
        self.assertEqual(box.cursor().shape(), Qt.CursorShape.SizeHorCursor)


if __name__ == "__main__":
    unittest.main()
