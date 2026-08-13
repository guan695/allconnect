import importlib.util
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from allconnect_core import Database, markdown_title


class AllConnectCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.db = Database(self.base / "allconnect.sqlite3")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_scans_create_no_sources_or_links(self):
        note_root = self.base / "笔记"
        source_root = self.base / "论文"
        note_root.mkdir()
        source_root.mkdir()
        first = note_root / "线性代数.md"
        second = note_root / "编码测试.md"
        first.write_text("# **向量空间**\n\n正文", encoding="utf-8")
        second.write_bytes("# 中文编码\n".encode("gb18030"))
        pdf = source_root / "论文 A.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")
        self.db.add_root(note_root, "note")
        self.db.add_root(source_root, "source")

        result = self.db.scan_notes()
        candidates = self.db.scan_source_candidates()

        self.assertEqual(result["scanned"], 2)
        self.assertEqual(markdown_title(first), "向量空间")
        self.assertEqual(markdown_title(second), "中文编码")
        self.assertEqual([item.title for item in candidates], ["论文 A"])
        self.assertEqual(
            self.db.counts(),
            {"notes": 2, "sources": 0, "links": 0, "group_links": 0},
        )
        self.assertEqual(self.db.bounded_graph([row["id"] for row in self.db.list_notes()])["notes"], [])

        note = self.db.list_notes(query="向量")[0]
        source_id, link_id = self.db.save_link_with_source(
            note["id"], str(pdf), "论文 A", "来源备注", "第 12 页", "支持该结论"
        )
        self.assertGreater(source_id, 0)
        self.assertGreater(link_id, 0)
        self.assertEqual(self.db.counts()["links"], 1)
        graph = self.db.bounded_graph([row["id"] for row in self.db.list_notes()])
        self.assertEqual(len(graph["notes"]), 1, "画布不得显示未关联笔记")
        self.assertEqual(len(graph["sources"]), 1)

        self.db.scan_notes()
        self.db.scan_source_candidates()
        self.assertEqual(self.db.counts()["links"], 1, "扫描不得创建或改变连接")
        link = self.db.get_link(link_id)
        self.assertEqual((link["locator"], link["comment"]), ("第 12 页", "支持该结论"))

    def test_overlap_missing_and_cascade_never_delete_files(self):
        root = self.base / "知识库"
        child = root / "专题"
        source_dir = self.base / "来源"
        child.mkdir(parents=True)
        source_dir.mkdir()
        note_path = child / "笔记.md"
        source_path = source_dir / "资料.pdf"
        note_path.write_text("# 笔记", encoding="utf-8")
        source_path.write_bytes(b"pdf")
        parent_id = self.db.add_root(root, "note")
        child_id = self.db.add_root(child, "note")
        self.db.scan_notes()
        self.assertEqual(self.db.counts()["notes"], 1, "重叠目录不得重复索引")

        note = self.db.list_notes()[0]
        self.assertEqual(note["root_id"], child_id)
        source_id, _ = self.db.save_link_with_source(
            note["id"], str(source_path), "资料", "", "", ""
        )
        self.db.disable_root(child_id)
        self.assertEqual(self.db.get_note(note["id"])["available"], 0)
        self.assertEqual(self.db.counts()["links"], 1)

        self.db.delete_source(source_id)
        self.assertTrue(source_path.is_file(), "删除数据库来源不得删除实际文件")
        self.assertEqual(self.db.counts()["links"], 0)
        self.assertEqual(self.db.counts()["sources"], 0)
        self.assertNotEqual(parent_id, child_id)

    def test_source_and_link_crud(self):
        note_root = self.base / "notes"
        note_root.mkdir()
        note_path = note_root / "n.md"
        note_path.write_text("# N", encoding="utf-8")
        file_path = self.base / "source.txt"
        file_path.write_text("source", encoding="utf-8")
        self.db.add_root(note_root, "note")
        self.db.scan_notes()
        note_id = self.db.list_notes()[0]["id"]

        source_id = self.db.create_source(str(file_path), "原始标题", "原始备注")
        with self.assertRaises(ValueError):
            self.db.create_source(str(file_path), "重复")
        self.db.update_source(source_id, str(file_path), "新标题", "新备注")
        source = self.db.get_source(source_id)
        self.assertEqual((source["title"], source["note"]), ("新标题", "新备注"))

        link_id = self.db.save_link(note_id, source_id, "p.1", "第一次")
        same_link_id = self.db.save_link(note_id, source_id, "p.2", "更新")
        self.assertEqual(link_id, same_link_id)
        self.assertEqual(self.db.get_link(link_id)["locator"], "p.2")
        self.db.delete_link(link_id)
        self.assertEqual(self.db.counts()["links"], 0)

    def test_group_connection_stays_one_when_group_grows(self):
        note_root = self.base / "笔记"
        group_dir = note_root / "线性代数"
        source_root = self.base / "来源"
        group_dir.mkdir(parents=True)
        source_root.mkdir()
        for index in range(10):
            (group_dir / f"{index:02d}.md").write_text(
                f"# 线性代数 {index}", encoding="utf-8"
            )
        pdf = source_root / "统一教材.pdf"
        pdf.write_bytes(b"%PDF")
        root_id = self.db.add_root(note_root, "note")
        self.db.add_root(source_root, "source")
        self.db.scan_notes()
        self.db.scan_source_candidates()
        self.assertEqual(self.db.counts()["group_links"], 0)
        self.assertEqual(self.db.counts()["links"], 0)

        source_id, link_id = self.db.save_group_link_with_source(
            root_id,
            "线性代数",
            str(pdf),
            "统一教材",
            "",
            "全书",
            "这批笔记的共同来源",
        )
        self.assertGreater(link_id, 0)
        self.assertEqual(self.db.counts()["group_links"], 1)
        self.assertEqual(self.db.counts()["links"], 0, "整体连接不得复制成单篇连接")
        self.assertEqual(self.db.get_group(root_id, "线性代数")["note_count"], 10)
        self.assertEqual(self.db.group_stats()[0]["source_count"], 1)

        (group_dir / "10.md").write_text("# 新增笔记", encoding="utf-8")
        self.db.scan_notes()
        self.assertEqual(self.db.get_group(root_id, "线性代数")["note_count"], 11)
        self.assertEqual(self.db.counts()["group_links"], 1)
        self.assertEqual(len(self.db.links_for_group(root_id, "线性代数")), 1)

        self.db.delete_source(source_id)
        self.assertEqual(self.db.counts()["group_links"], 0)
        self.assertTrue(pdf.is_file(), "删除整体来源记录不得删除实际文件")

    def test_v1_database_migrates_to_group_links(self):
        legacy_path = self.base / "legacy.sqlite3"
        legacy = Database(legacy_path)
        legacy.close()
        connection = sqlite3.connect(legacy_path)
        connection.execute("DROP TABLE group_links")
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
        connection.close()

        migrated = Database(legacy_path)
        self.assertEqual(migrated.conn.execute("PRAGMA user_version").fetchone()[0], 2)
        self.assertEqual(migrated.counts()["group_links"], 0)
        migrated.close()

    def test_two_thousand_nodes_are_bounded(self):
        root = self.base / "large"
        root.mkdir()
        root_id = self.db.add_root(root, "note")
        with self.db.conn:
            self.db.conn.executemany(
                """
                INSERT INTO notes(root_id, path, path_key, title, group_name, available)
                VALUES (?, ?, ?, ?, '组', 1)
                """,
                [
                    (root_id, str(root / f"n{i}.md"), f"note-{i}", f"笔记 {i}")
                    for i in range(1000)
                ],
            )
            self.db.conn.executemany(
                """
                INSERT INTO sources(
                    kind, location, location_key, title, available, created_at, updated_at
                ) VALUES ('web', ?, ?, ?, 1, 'now', 'now')
                """,
                [(f"https://example.com/{i}", f"url-{i}", f"来源 {i}") for i in range(1000)],
            )
            self.db.conn.executemany(
                """
                INSERT INTO links(note_id, source_id, created_at, updated_at)
                VALUES (?, ?, 'now', 'now')
                """,
                [(i, i) for i in range(1, 1001)],
            )

        note_ids = [row["id"] for row in self.db.list_notes(limit=2000)]
        graph = self.db.bounded_graph(note_ids, 150)
        self.assertEqual(
            self.db.counts(),
            {"notes": 1000, "sources": 1000, "links": 1000, "group_links": 0},
        )
        self.assertLessEqual(len(graph["notes"]) + len(graph["sources"]), 150)
        self.assertTrue(graph["truncated"])
        self.assertEqual(self.db.group_stats()[0]["note_count"], 1000)

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 尚未安装")
    def test_qt_window_smoke(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from allconnect import LinkDialog, MainWindow, NodeItem

        app = QApplication.instance() or QApplication([])
        window = MainWindow(self.db, auto_refresh=False, owns_db=False)
        self.assertIn("AllConnect", window.windowTitle())
        node = NodeItem("可见标题", "可见副标题", "#ffffff", {"kind": "note"}, lambda _: None)
        self.assertEqual(len(node.childItems()), 2, "画布节点必须保留文字子项")
        dialog = LinkDialog("测试笔记")
        self.assertTrue(dialog.file_location.isReadOnly())
        self.assertFalse(hasattr(dialog, "tabs"), "连接窗口只保留本地文件选择")
        dialog.close()
        window.close()
        app.processEvents()

    @unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 尚未安装")
    def test_root_tree_is_navigation_only(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from allconnect import MainWindow

        root = self.base / "root"
        child = root / "child"
        child.mkdir(parents=True)
        (child / "a.md").write_text("# A", encoding="utf-8")
        self.db.add_root(root, "note")
        self.db.scan_notes()
        app = QApplication.instance() or QApplication([])
        window = MainWindow(self.db, auto_refresh=False, owns_db=False)
        root_item = window.group_tree.topLevelItem(0)
        window._group_clicked(root_item)
        self.assertEqual(window.note_list.count(), 0, "顶层目录不得显示所有后代笔记")
        self.assertIn("具体子文件夹", window.statusBar().currentMessage())
        child_item = root_item.child(0)
        window._group_clicked(child_item)
        self.assertEqual(window.note_list.count(), 1)
        self.assertEqual(window.note_list.item(0).text(), "A")
        window.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)
