from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStyle,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from allconnect_core import (
    DEFAULT_DB_PATH,
    Database,
    ROOT_GROUP,
    source_spec,
)


NODE_WIDTH = 280
NODE_HEIGHT = 74
GRAPH_LIMIT = 150
KIND_LABELS = {"pdf": "PDF", "web": "网页", "file": "文件"}


def shortened(text: str, limit: int = 54) -> str:
    text = text.replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


class NodeItem(QGraphicsRectItem):
    def __init__(self, title: str, subtitle: str, color: str, meta: dict, activate):
        super().__init__(0, 0, NODE_WIDTH, NODE_HEIGHT)
        self.meta = meta
        self.activate = activate
        self.base_color = QColor(color)
        self.setBrush(self.base_color)
        self.setPen(QPen(QColor("#d9e1eb"), 1.2))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setToolTip(f"{title}\n{subtitle}".strip())

        title_item = QGraphicsTextItem(shortened(title), self)
        title_item.setDefaultTextColor(QColor("#172033"))
        title_font = QFont("Microsoft YaHei UI", 10)
        title_font.setBold(True)
        title_item.setFont(title_font)
        title_item.setTextWidth(NODE_WIDTH - 24)
        title_item.setPos(12, 8)
        title_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

        subtitle_item = QGraphicsTextItem(shortened(subtitle, 64), self)
        subtitle_item.setDefaultTextColor(QColor("#637083"))
        subtitle_item.setFont(QFont("Microsoft YaHei UI", 8))
        subtitle_item.setTextWidth(NODE_WIDTH - 24)
        subtitle_item.setPos(12, 38)
        subtitle_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.labels = [title_item, subtitle_item]

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self.setPen(QPen(QColor("#315efb") if value else QColor("#d9e1eb"), 2.4 if value else 1.2))
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event):
        self.activate(self.meta)
        event.accept()


class GraphView(QGraphicsView):
    node_selected = Signal(dict)
    node_activated = Signal(dict)

    def __init__(self):
        self.graph_scene = QGraphicsScene()
        super().__init__(self.graph_scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor("#f7f9fc"))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.graph_scene.selectionChanged.connect(self._selection_changed)

    def _selection_changed(self):
        selected = [item for item in self.graph_scene.selectedItems() if isinstance(item, NodeItem)]
        if selected:
            self.node_selected.emit(selected[0].meta)

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        current = self.transform().m11()
        if 0.25 <= current * factor <= 3.5:
            self.scale(factor, factor)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            selected = [item for item in self.graph_scene.selectedItems() if isinstance(item, NodeItem)]
            if selected:
                self.node_activated.emit(selected[0].meta)
                return
        super().keyPressEvent(event)

    def _activate(self, meta: dict):
        self.node_activated.emit(meta)

    def clear_graph(self):
        self.graph_scene.clear()
        self.resetTransform()

    def render_empty(self, message: str = "当前范围还没有建立连接"):
        self.clear_graph()
        empty = QGraphicsTextItem(message)
        empty.setDefaultTextColor(QColor("#7a8798"))
        empty.setFont(QFont("Microsoft YaHei UI", 12))
        self.graph_scene.addItem(empty)
        self.graph_scene.setSceneRect(QRectF(-60, -60, 500, 180))

    def fit_content(self):
        bounds = self.graph_scene.itemsBoundingRect()
        if not bounds.isEmpty():
            self.fitInView(bounds.adjusted(-50, -50, 50, 50), Qt.AspectRatioMode.KeepAspectRatio)
            if self.transform().m11() > 1.0:
                self.resetTransform()

    def render_overview(self, groups: list[dict], edges: list[tuple]):
        if not groups:
            self.render_empty("还没有任何已关联对象")
            return
        self.clear_graph()
        positions: dict[tuple[int, str], tuple[float, float]] = {}
        columns = 3
        for index, group in enumerate(groups):
            row, column = divmod(index, columns)
            x, y = column * 350.0, row * 130.0
            positions[(group["root_id"], group["group_name"])] = (x, y)

        for left, right, weight in edges:
            if left not in positions or right not in positions:
                continue
            x1, y1 = positions[left]
            x2, y2 = positions[right]
            line = QGraphicsLineItem(
                x1 + NODE_WIDTH / 2,
                y1 + NODE_HEIGHT / 2,
                x2 + NODE_WIDTH / 2,
                y2 + NODE_HEIGHT / 2,
            )
            line.setPen(QPen(QColor("#aab8cc"), min(1.0 + weight * 0.6, 6.0)))
            line.setZValue(-1)
            line.setToolTip(f"共享 {weight} 个来源")
            self.graph_scene.addItem(line)

        for group in groups:
            key = (group["root_id"], group["group_name"])
            x, y = positions[key]
            root_name = Path(group["root_path"]).name
            title = root_name if group["group_name"] == "（根目录）" else f"{root_name} / {group['group_name']}"
            subtitle = f"{group['note_count']} 篇笔记 · {group['source_count']} 个已连来源"
            if group["missing_count"]:
                subtitle += f" · {group['missing_count']} 个不可用"
            item = NodeItem(
                title,
                subtitle,
                "#e2ecff",
                {
                    "kind": "group",
                    "root_id": group["root_id"],
                    "group_name": group["group_name"],
                    "title": title,
                    "subtitle": subtitle,
                },
                self._activate,
            )
            item.setPos(x, y)
            self.graph_scene.addItem(item)
        self.graph_scene.setSceneRect(self.graph_scene.itemsBoundingRect().adjusted(-80, -80, 80, 80))
        self.fit_content()

    def render_relation_graph(self, data: dict):
        self.clear_graph()
        notes = data["notes"]
        sources = data["sources"]
        link_by_pair = {(link["note_id"], link["source_id"]): link for link in data["links"]}
        positions: dict[tuple[str, int], tuple[float, float]] = {}

        for index, note in enumerate(notes):
            positions[("note", note["id"])] = (0.0, index * 100.0)
        for index, source in enumerate(sources):
            positions[("source", source["id"])] = (650.0, index * 100.0)

        for link in data["links"]:
            left = positions.get(("note", link["note_id"]))
            right = positions.get(("source", link["source_id"]))
            if not left or not right:
                continue
            line = QGraphicsLineItem(
                left[0] + NODE_WIDTH,
                left[1] + NODE_HEIGHT / 2,
                right[0],
                right[1] + NODE_HEIGHT / 2,
            )
            line.setPen(QPen(QColor("#9dabc0"), 1.5))
            line.setZValue(-1)
            tooltip = " · ".join(part for part in (link["locator"], link["comment"]) if part)
            line.setToolTip(tooltip or "手动连接")
            self.graph_scene.addItem(line)

        one_source = sources[0]["id"] if len(sources) == 1 else None
        one_note = notes[0]["id"] if len(notes) == 1 else None
        for note in notes:
            link = link_by_pair.get((note["id"], one_source)) if one_source else None
            meta = {"kind": "note", "id": note["id"], "link_id": link["id"] if link else None}
            item = NodeItem(
                note["title"],
                "笔记" if note["available"] else "笔记 · 文件不可用",
                "#dce9ff" if note["available"] else "#e7e9ed",
                meta,
                self._activate,
            )
            item.setPos(*positions[("note", note["id"])])
            self.graph_scene.addItem(item)

        colors = {"pdf": "#ffe4dc", "web": "#ddf5e8", "file": "#eee5ff"}
        for source in sources:
            link = link_by_pair.get((one_note, source["id"])) if one_note else None
            meta = {"kind": "source", "id": source["id"], "link_id": link["id"] if link else None}
            item = NodeItem(
                source["title"],
                KIND_LABELS[source["kind"]] if source["available"] else f"{KIND_LABELS[source['kind']]} · 文件不可用",
                colors[source["kind"]] if source["available"] else "#e7e9ed",
                meta,
                self._activate,
            )
            item.setPos(*positions[("source", source["id"])])
            self.graph_scene.addItem(item)

        if not notes and not sources:
            self.render_empty()
            return
        self.graph_scene.setSceneRect(self.graph_scene.itemsBoundingRect().adjusted(-100, -100, 100, 100))
        self.fit_content()

    def render_group_graph(self, group: dict, rows: list):
        if not rows:
            self.render_empty("这个目录组还没有建立整体连接")
            return
        self.clear_graph()
        group_y = max(0.0, (len(rows) - 1) * 50.0)
        group_meta = {
            "kind": "group",
            "root_id": group["root_id"],
            "group_name": group["group_name"],
            "title": group["title"],
            "subtitle": f"{group['note_count']} 篇笔记 · 整体来源",
            "path": group["path"],
        }
        group_item = NodeItem(
            group["title"],
            group_meta["subtitle"],
            "#e2ecff",
            group_meta,
            self._activate,
        )
        group_item.setPos(0, group_y)
        self.graph_scene.addItem(group_item)

        colors = {"pdf": "#ffe4dc", "web": "#ddf5e8", "file": "#eee5ff"}
        for index, row in enumerate(rows):
            source_y = index * 100.0
            line = QGraphicsLineItem(
                NODE_WIDTH,
                group_y + NODE_HEIGHT / 2,
                650.0,
                source_y + NODE_HEIGHT / 2,
            )
            line.setPen(QPen(QColor("#7b8faa"), 2.0))
            line.setZValue(-1)
            line.setToolTip(" · ".join(part for part in (row["locator"], row["comment"]) if part) or "目录整体连接")
            self.graph_scene.addItem(line)
            source_item = NodeItem(
                row["title"],
                f"{KIND_LABELS[row['kind']]} · 目录整体来源",
                colors[row["kind"]] if row["available"] else "#e7e9ed",
                {
                    "kind": "source",
                    "id": row["source_id"],
                    "link_id": row["link_id"],
                    "link_kind": "group",
                },
                self._activate,
            )
            source_item.setPos(650.0, source_y)
            self.graph_scene.addItem(source_item)
        self.graph_scene.setSceneRect(self.graph_scene.itemsBoundingRect().adjusted(-100, -100, 100, 100))
        self.fit_content()

    def render_source_graph(self, source: dict, note_rows: list, group_rows: list):
        if not note_rows and not group_rows:
            self.render_empty("这个来源当前没有关联对象")
            return
        self.clear_graph()
        targets = [("note", row) for row in note_rows] + [("group", row) for row in group_rows]
        source_y = max(0.0, (len(targets) - 1) * 50.0)
        source_item = NodeItem(
            source["title"],
            KIND_LABELS[source["kind"]],
            {"pdf": "#ffe4dc", "web": "#ddf5e8", "file": "#eee5ff"}[source["kind"]]
            if source["available"]
            else "#e7e9ed",
            {"kind": "source", "id": source["id"]},
            self._activate,
        )
        source_item.setPos(650.0, source_y)
        self.graph_scene.addItem(source_item)

        for index, (kind, row) in enumerate(targets):
            y = index * 100.0
            line = QGraphicsLineItem(
                NODE_WIDTH,
                y + NODE_HEIGHT / 2,
                650.0,
                source_y + NODE_HEIGHT / 2,
            )
            line.setPen(QPen(QColor("#7b8faa"), 2.0 if kind == "group" else 1.5))
            line.setZValue(-1)
            line.setToolTip(" · ".join(part for part in (row["locator"], row["comment"]) if part) or "手动连接")
            self.graph_scene.addItem(line)
            if kind == "note":
                title = row["title"]
                subtitle = "笔记" if row["available"] else "笔记 · 文件不可用"
                color = "#dce9ff" if row["available"] else "#e7e9ed"
                meta = {
                    "kind": "note",
                    "id": row["note_id"],
                    "link_id": row["link_id"],
                    "link_kind": "note",
                }
            else:
                root_name = Path(row["root_path"]).name
                title = root_name if row["group_name"] == "（根目录）" else f"{root_name} / {row['group_name']}"
                subtitle = f"目录整体 · {row['note_count']} 篇笔记"
                color = "#e2ecff"
                meta = {
                    "kind": "group",
                    "root_id": row["root_id"],
                    "group_name": row["group_name"],
                    "title": title,
                    "subtitle": subtitle,
                    "link_id": row["link_id"],
                    "link_kind": "group",
                }
            item = NodeItem(title, subtitle, color, meta, self._activate)
            item.setPos(0, y)
            self.graph_scene.addItem(item)
        self.graph_scene.setSceneRect(self.graph_scene.itemsBoundingRect().adjusted(-100, -100, 100, 100))
        self.fit_content()


class SourceDialog(QDialog):
    def __init__(self, parent=None, source=None):
        super().__init__(parent)
        self.setWindowTitle("编辑来源" if source else "新增来源")
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        location_row = QHBoxLayout()
        self.location = QLineEdit(source["location"] if source else "")
        browse = QPushButton("选择文件…")
        browse.clicked.connect(self._browse)
        location_row.addWidget(self.location, 1)
        location_row.addWidget(browse)
        form.addRow("文件路径或网址", location_row)
        self.title = QLineEdit(source["title"] if source else "")
        self.note = QPlainTextEdit(source["note"] if source else "")
        self.note.setMaximumHeight(100)
        form.addRow("显示标题", self.title)
        form.addRow("来源备注", self.note)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择来源文件")
        if path:
            self.location.setText(path)
            if not self.title.text().strip():
                self.title.setText(Path(path).stem)

    def _validate(self):
        try:
            source_spec(self.location.text())
        except ValueError as error:
            QMessageBox.warning(self, "无法保存", str(error))
            return
        self.accept()

    def values(self) -> tuple[str, str, str]:
        return self.location.text().strip(), self.title.text().strip(), self.note.toPlainText().strip()


class LinkEditDialog(QDialog):
    def __init__(self, parent=None, locator: str = "", comment: str = ""):
        super().__init__(parent)
        self.setWindowTitle("编辑连接")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.locator = QLineEdit(locator)
        self.locator.setPlaceholderText("例如：第 12 页、§3.2")
        self.comment = QPlainTextEdit(comment)
        self.comment.setMaximumHeight(130)
        form.addRow("页码/章节", self.locator)
        form.addRow("关系备注", self.comment)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str]:
        return self.locator.text().strip(), self.comment.toPlainText().strip()


class LinkDialog(QDialog):
    def __init__(self, target_title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("手动建立连接")
        self.resize(680, 360)
        layout = QVBoxLayout(self)
        note_label = QLabel(f"连接目标：{target_title}")
        note_label.setObjectName("dialogTitle")
        layout.addWidget(note_label)

        file_box = QGroupBox("选择本地来源文件")
        file_form = QFormLayout(file_box)
        file_row = QHBoxLayout()
        self.file_location = QLineEdit()
        self.file_location.setReadOnly(True)
        self.file_location.setPlaceholderText("点击右侧按钮，在本地文件窗口中选择来源…")
        browse = QPushButton("选择文件…")
        browse.clicked.connect(self._browse_file)
        file_row.addWidget(self.file_location, 1)
        file_row.addWidget(browse)
        file_form.addRow("本地文件", file_row)
        layout.addWidget(file_box)

        relation_box = QGroupBox("连接信息")
        relation_form = QFormLayout(relation_box)
        self.locator = QLineEdit()
        self.locator.setPlaceholderText("例如：第 12 页、§3.2")
        self.comment = QPlainTextEdit()
        self.comment.setMaximumHeight(90)
        relation_form.addRow("页码/章节", self.locator)
        relation_form.addRow("关系备注", self.comment)
        layout.addWidget(relation_box)

        notice = QLabel("文件名会自动作为来源标题；只有点击“保存连接”才会创建关系。")
        notice.setObjectName("notice")
        layout.addWidget(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择来源文件")
        if path:
            self.file_location.setText(path)

    def _validate(self):
        try:
            source_spec(self.file_location.text())
        except ValueError as error:
            QMessageBox.warning(self, "无法保存", str(error))
            return
        self.accept()

    def values(self) -> tuple[dict, str, str]:
        location = self.file_location.text().strip()
        return (
            {
                "location": location,
                "title": Path(location).stem,
            },
            self.locator.text().strip(),
            self.comment.toPlainText().strip(),
        )


class RootSettingsDialog(QDialog):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        self.changed = False
        self.setWindowTitle("扫描目录设置")
        self.resize(620, 440)
        layout = QVBoxLayout(self)
        columns = QHBoxLayout()
        self.note_list = self._root_box(columns, "笔记目录（递归索引 Markdown）", "note")
        layout.addLayout(columns, 1)
        notice = QLabel("移除笔记目录只会停止扫描并保留历史连接，不会删除任何文件。")
        notice.setObjectName("notice")
        layout.addWidget(notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.clicked.connect(self.accept)
        layout.addWidget(buttons)
        self._reload()

    def _root_box(self, parent_layout: QHBoxLayout, title: str, role: str) -> QListWidget:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        listing = QListWidget()
        actions = QHBoxLayout()
        add = QPushButton("添加…")
        remove = QPushButton("移除")
        add.clicked.connect(lambda: self._add(role))
        remove.clicked.connect(lambda: self._remove(listing))
        actions.addWidget(add)
        actions.addWidget(remove)
        layout.addWidget(listing, 1)
        layout.addLayout(actions)
        parent_layout.addWidget(box, 1)
        return listing

    def _reload(self):
        self.note_list.clear()
        for root in self.db.list_roots("note"):
            item = QListWidgetItem(root["path"])
            item.setData(Qt.ItemDataRole.UserRole, root["id"])
            self.note_list.addItem(item)

    def _add(self, role: str):
        path = QFileDialog.getExistingDirectory(self, "选择目录")
        if not path:
            return
        try:
            self.db.add_root(path, role)
        except ValueError as error:
            QMessageBox.warning(self, "无法添加", str(error))
            return
        self.changed = True
        self._reload()

    def _remove(self, listing: QListWidget):
        item = listing.currentItem()
        if not item:
            return
        if QMessageBox.question(
            self,
            "移除目录",
            "确定停止扫描这个目录吗？历史连接会保留，实际文件不会被删除。",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.db.disable_root(item.data(Qt.ItemDataRole.UserRole))
        self.changed = True
        self._reload()


class MainWindow(QMainWindow):
    def __init__(self, db: Database, auto_refresh: bool = True, owns_db: bool = True):
        super().__init__()
        self.db = db
        self.owns_db = owns_db
        self.current_meta: dict | None = None
        self.current_group: tuple[int | None, str | None] = (None, None)
        self.setWindowTitle("AllConnect · 笔记来源连接器")
        self.resize(1520, 900)
        self.setMinimumSize(1100, 680)
        self._build_ui()
        self._reload_groups()
        self._reload_sources()
        self.show_overview()
        if auto_refresh:
            QTimer.singleShot(0, self.refresh_all)

    def _build_ui(self):
        toolbar = QToolBar("主要操作")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(toolbar)
        for text, slot in (
            ("刷新索引", self.refresh_all),
            ("目录设置", self.open_root_settings),
            ("手动连接", self.add_link),
            ("全局总览", self.show_overview),
            ("适应画布", self._fit_graph),
        ):
            action = QAction(text, self)
            action.triggered.connect(slot)
            toolbar.addAction(action)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_left_panel())
        self.graph = GraphView()
        self.graph.node_selected.connect(self._inspect_meta)
        self.graph.node_activated.connect(self._activate_meta)
        splitter.addWidget(self.graph)
        splitter.addWidget(self._build_inspector())
        splitter.setSizes([310, 860, 350])
        splitter.setStretchFactor(1, 1)
        self.setCentralWidget(splitter)
        self.statusBar().showMessage("就绪")

    def _build_left_panel(self) -> QWidget:
        tabs = QTabWidget()
        tabs.setMinimumWidth(260)

        notes_tab = QWidget()
        notes_layout = QVBoxLayout(notes_tab)
        self.note_search = QLineEdit()
        self.note_search.setPlaceholderText("搜索笔记标题或路径…")
        self.note_search.textChanged.connect(self._search_notes)
        self.group_tree = QTreeWidget()
        self.group_tree.setHeaderLabels(["目录分组", "笔记"])
        self.group_tree.setColumnWidth(0, 205)
        self.group_tree.setColumnWidth(1, 48)
        self.group_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.group_tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.group_tree.setUniformRowHeights(True)
        self.group_tree.itemClicked.connect(self._group_clicked)
        self.note_list = QListWidget()
        self.note_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.note_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.note_list.setUniformItemSizes(True)
        self.note_list.itemSelectionChanged.connect(self._note_selected)
        self.note_list.itemDoubleClicked.connect(lambda item: self._open_meta(item.data(Qt.ItemDataRole.UserRole)))
        notes_layout.addWidget(self.note_search)
        notes_layout.addWidget(QLabel("目录分组"))
        notes_layout.addWidget(self.group_tree, 1)
        notes_layout.addWidget(QLabel("笔记"))
        notes_layout.addWidget(self.note_list, 2)
        tabs.addTab(notes_tab, "笔记")

        sources_tab = QWidget()
        sources_layout = QVBoxLayout(sources_tab)
        self.source_search = QLineEdit()
        self.source_search.setPlaceholderText("搜索已保存来源…")
        self.source_search.textChanged.connect(self._reload_sources)
        self.source_list = QListWidget()
        self.source_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.source_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.source_list.setUniformItemSizes(True)
        self.source_list.itemSelectionChanged.connect(self._source_selected)
        self.source_list.itemDoubleClicked.connect(lambda item: self._open_meta(item.data(Qt.ItemDataRole.UserRole)))
        sources_layout.addWidget(self.source_search)
        sources_layout.addWidget(self.source_list, 1)
        tabs.addTab(sources_tab, "已保存来源")
        return tabs

    def _build_inspector(self) -> QWidget:
        panel = QWidget()
        panel.setMinimumWidth(300)
        layout = QVBoxLayout(panel)
        title = QLabel("详情")
        title.setObjectName("panelTitle")
        layout.addWidget(title)
        box = QGroupBox()
        form = QFormLayout(box)
        self.detail_title = QLabel("请选择节点")
        self.detail_title.setWordWrap(True)
        self.detail_kind = QLabel("—")
        self.detail_location = QLabel("—")
        self.detail_location.setWordWrap(True)
        self.detail_location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_locator = QLabel("—")
        self.detail_locator.setWordWrap(True)
        self.detail_note = QPlainTextEdit()
        self.detail_note.setReadOnly(True)
        self.detail_note.setMaximumHeight(160)
        form.addRow("标题", self.detail_title)
        form.addRow("类型", self.detail_kind)
        form.addRow("位置", self.detail_location)
        form.addRow("页码/章节", self.detail_locator)
        form.addRow("备注", self.detail_note)
        layout.addWidget(box)

        self.open_button = QPushButton("打开")
        self.link_button = QPushButton("手动建立连接")
        self.edit_source_button = QPushButton("编辑来源")
        self.delete_source_button = QPushButton("删除来源")
        self.edit_link_button = QPushButton("编辑当前连接")
        self.delete_link_button = QPushButton("解除当前连接")
        self.open_button.clicked.connect(self.open_current)
        self.link_button.clicked.connect(self.add_link)
        self.edit_source_button.clicked.connect(self.edit_source)
        self.delete_source_button.clicked.connect(self.delete_source)
        self.edit_link_button.clicked.connect(self.edit_link)
        self.delete_link_button.clicked.connect(self.delete_link)
        for button in (
            self.open_button,
            self.link_button,
            self.edit_source_button,
            self.delete_source_button,
            self.edit_link_button,
            self.delete_link_button,
        ):
            layout.addWidget(button)
        layout.addStretch(1)
        self._set_action_visibility()
        return panel

    def _fit_graph(self):
        self.graph.fit_content()

    def refresh_all(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.statusBar().showMessage("正在刷新笔记索引…")
        QApplication.processEvents()
        try:
            # ponytail: synchronous scans keep the app dependency-free; move to a worker only if real scans become slow.
            result = self.db.scan_notes()
            self.db.refresh_source_availability()
            self._reload_groups()
            self._reload_sources()
            self.show_overview()
            counts = self.db.counts()
            self.statusBar().showMessage(
                f"已索引 {result['scanned']} 篇笔记；"
                f"已有 {counts['sources']} 个关联来源、{counts['links']} 条单篇连接、"
                f"{counts['group_links']} 条目录整体连接"
            )
        except Exception as error:
            QMessageBox.critical(self, "刷新失败", str(error))
        finally:
            QApplication.restoreOverrideCursor()

    def _reload_groups(self):
        self.group_tree.clear()
        roots: dict[int, QTreeWidgetItem] = {}
        for group in self.db.group_stats():
            root_item = roots.get(group["root_id"])
            if not root_item:
                root_item = QTreeWidgetItem([Path(group["root_path"]).name, ""])
                root_item.setToolTip(0, group["root_path"])
                root_item.setData(
                    0,
                    Qt.ItemDataRole.UserRole,
                    {"root_id": group["root_id"], "group_name": None},
                )
                self.group_tree.addTopLevelItem(root_item)
                roots[group["root_id"]] = root_item
            group_label = "本目录文件" if group["group_name"] == ROOT_GROUP else group["group_name"]
            child = QTreeWidgetItem([group_label, str(group["note_count"])])
            child.setData(
                0,
                Qt.ItemDataRole.UserRole,
                {"root_id": group["root_id"], "group_name": group["group_name"]},
            )
            root_item.addChild(child)
        self.group_tree.expandAll()

    def _reload_sources(self, *_):
        if not hasattr(self, "source_list"):
            return
        self.source_list.blockSignals(True)
        self.source_list.clear()
        for source in self.db.list_sources(self.source_search.text()):
            status = "" if source["available"] else " · 不可用"
            item = QListWidgetItem(f"{source['title']}\n{KIND_LABELS[source['kind']]}{status}")
            item.setData(Qt.ItemDataRole.UserRole, {"kind": "source", "id": source["id"]})
            item.setToolTip(source["location"])
            self.source_list.addItem(item)
        self.source_list.blockSignals(False)

    def show_overview(self):
        self.current_group = (None, None)
        self.current_meta = None
        groups = [group for group in self.db.group_stats() if group["source_count"] > 0]
        self.graph.render_overview(groups, self.db.group_edges())
        self._clear_inspector("已关联对象总览")

    def _group_clicked(self, item: QTreeWidgetItem):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        self.current_group = (data["root_id"], data["group_name"])
        if data["group_name"] is None:
            item.setExpanded(True)
            self.note_search.blockSignals(True)
            self.note_search.clear()
            self.note_search.blockSignals(False)
            self._show_root_placeholder()
            return
        self.note_search.blockSignals(True)
        self.note_search.clear()
        self.note_search.blockSignals(False)
        self._load_group_or_search()

    def _search_notes(self):
        self._load_group_or_search()

    def _load_group_or_search(self):
        query = self.note_search.text().strip()
        root_id, group_name = self.current_group
        if not query and root_id is not None and group_name is None:
            self._show_root_placeholder()
            return
        if query:
            notes = self.db.list_notes(query=query)
        elif root_id is not None:
            notes = self.db.list_notes(root_id=root_id, group_name=group_name)
        else:
            notes = self.db.list_notes()
        self.note_list.blockSignals(True)
        self.note_list.clear()
        title_counts = Counter(note["title"] for note in notes)
        for note in notes:
            status = "" if note["available"] else " · 不可用"
            title = note["title"]
            if title_counts[title] > 1:
                filename = Path(note["path"]).stem
                title = f"{title} · {filename}" if filename != title else f"{title} · {Path(note['path']).parent.name}"
            item = QListWidgetItem(f"{title}{status}")
            item.setData(Qt.ItemDataRole.UserRole, {"kind": "note", "id": note["id"]})
            item.setToolTip(note["path"])
            self.note_list.addItem(item)
        self.note_list.blockSignals(False)
        if not query and root_id is not None and group_name is not None:
            self._show_group_focus(root_id, group_name)
            return
        self.current_meta = None
        self._clear_inspector("搜索结果" if query else "根目录总览")
        data = self.db.bounded_graph([row["id"] for row in notes], GRAPH_LIMIT)
        self.graph.render_relation_graph(data)
        message = (
            f"当前范围 {len(notes)} 篇笔记；画布显示 "
            f"{len(data['notes'])} 篇已关联笔记、{len(data['sources'])} 个来源"
        )
        if data["truncated"]:
            message += f"；画布最多显示 {GRAPH_LIMIT} 个节点，请缩小搜索范围"
        self.statusBar().showMessage(message)

    def _show_root_placeholder(self):
        self.note_list.blockSignals(True)
        self.note_list.clear()
        self.note_list.blockSignals(False)
        self.current_meta = None
        self.graph.render_empty("请选择左侧的具体子文件夹")
        self._clear_inspector("请选择具体子文件夹")
        self.statusBar().showMessage("顶层目录仅用于导航；请选择一个具体子文件夹查看笔记")

    def _note_selected(self):
        items = self.note_list.selectedItems()
        if not items:
            return
        meta = items[0].data(Qt.ItemDataRole.UserRole)
        self._show_note_focus(meta["id"])

    def _source_selected(self):
        items = self.source_list.selectedItems()
        if not items:
            return
        meta = items[0].data(Qt.ItemDataRole.UserRole)
        self._show_source_focus(meta["id"])

    def _show_note_focus(self, note_id: int):
        note = self.db.get_note(note_id)
        if not note:
            return
        self.graph.render_relation_graph(self.db.bounded_graph([note_id], GRAPH_LIMIT))
        self._inspect_meta({"kind": "note", "id": note_id})
        self.statusBar().showMessage(f"已聚焦笔记：{note['title']}")

    def _show_group_focus(self, root_id: int, group_name: str):
        group = self.db.get_group(root_id, group_name)
        if not group:
            return
        rows = self.db.links_for_group(root_id, group_name)
        self.graph.render_group_graph(group, rows)
        self._inspect_meta(
            {
                "kind": "group",
                "root_id": root_id,
                "group_name": group_name,
                "title": group["title"],
                "subtitle": f"{group['note_count']} 篇笔记 · {len(rows)} 个整体来源",
                "path": group["path"],
            }
        )
        self.statusBar().showMessage(
            f"目录组“{group['title']}”：{group['note_count']} 篇笔记、{len(rows)} 个整体来源"
        )

    def _show_source_focus(self, source_id: int):
        source = self.db.get_source(source_id)
        if not source:
            return
        note_rows = self.db.links_for_source(source_id)
        group_rows = self.db.group_links_for_source(source_id)
        note_count, group_count = len(note_rows), len(group_rows)
        total = note_count + group_count
        truncated = total + 1 > GRAPH_LIMIT
        group_rows = group_rows[: GRAPH_LIMIT - 1]
        note_rows = note_rows[: max(0, GRAPH_LIMIT - 1 - len(group_rows))]
        self.graph.render_source_graph(dict(source), note_rows, group_rows)
        self._inspect_meta({"kind": "source", "id": source_id})
        message = f"来源连接了 {note_count} 篇笔记、{group_count} 个目录整体"
        if truncated:
            message += f"；画布最多显示 {GRAPH_LIMIT} 个节点"
        self.statusBar().showMessage(message)

    def _inspect_meta(self, meta: dict):
        self.current_meta = meta
        kind = meta["kind"]
        link = None
        if meta.get("link_id"):
            link = (
                self.db.get_group_link(meta["link_id"])
                if meta.get("link_kind") == "group"
                else self.db.get_link(meta["link_id"])
            )
        if kind == "group":
            group = self.db.get_group(meta["root_id"], meta["group_name"])
            if not group:
                return
            self.detail_title.setText(group["title"])
            self.detail_kind.setText(f"笔记目录组 · {group['note_count']} 篇笔记")
            self.detail_location.setText(group["path"])
            self.detail_locator.setText(link["locator"] if link and link["locator"] else "—")
            detail = meta.get("subtitle", "")
            if link and link["comment"]:
                detail += ("\n\n当前整体连接：" if detail else "当前整体连接：") + link["comment"]
            self.detail_note.setPlainText(detail)
        elif kind == "note":
            note = self.db.get_note(meta["id"])
            if not note:
                return
            self.detail_title.setText(note["title"])
            self.detail_kind.setText("Markdown 笔记" if note["available"] else "Markdown 笔记 · 文件不可用")
            self.detail_location.setText(note["path"])
            self.detail_locator.setText(link["locator"] if link and link["locator"] else "—")
            self.detail_note.setPlainText(link["comment"] if link else "")
        elif kind == "source":
            source = self.db.get_source(meta["id"])
            if not source:
                return
            self.detail_title.setText(source["title"])
            self.detail_kind.setText(KIND_LABELS[source["kind"]] + ("" if source["available"] else " · 文件不可用"))
            self.detail_location.setText(source["location"])
            self.detail_locator.setText(link["locator"] if link and link["locator"] else "—")
            combined = source["note"]
            if link and link["comment"]:
                combined += ("\n\n当前连接：" if combined else "当前连接：") + link["comment"]
            self.detail_note.setPlainText(combined)
        self._set_action_visibility()

    def _clear_inspector(self, title: str):
        self.detail_title.setText(title)
        self.detail_kind.setText("—")
        self.detail_location.setText("—")
        self.detail_locator.setText("—")
        self.detail_note.clear()
        self._set_action_visibility()

    def _set_action_visibility(self):
        meta = self.current_meta or {}
        kind = meta.get("kind")
        self.open_button.setVisible(kind in {"note", "source", "group"})
        self.link_button.setVisible(kind == "note" or (kind == "group" and meta.get("group_name") is not None))
        self.link_button.setText("手动建立整体连接" if kind == "group" else "手动建立连接")
        self.edit_source_button.setVisible(kind == "source")
        self.delete_source_button.setVisible(kind == "source")
        self.edit_link_button.setVisible(bool(meta.get("link_id")))
        self.delete_link_button.setVisible(bool(meta.get("link_id")))

    def _activate_meta(self, meta: dict):
        if meta["kind"] == "group":
            self.current_group = (meta["root_id"], meta["group_name"])
            self.note_search.blockSignals(True)
            self.note_search.clear()
            self.note_search.blockSignals(False)
            self._load_group_or_search()
        else:
            self._open_meta(meta)

    def _open_meta(self, meta: dict):
        if meta["kind"] == "note":
            row = self.db.get_note(meta["id"])
            location = row["path"] if row else ""
            url = QUrl.fromLocalFile(location)
            exists = Path(location).is_file()
        elif meta["kind"] == "source":
            row = self.db.get_source(meta["id"])
            if not row:
                return
            location = row["location"]
            url = QUrl(location) if row["kind"] == "web" else QUrl.fromLocalFile(location)
            exists = row["kind"] == "web" or Path(location).is_file()
        elif meta["kind"] == "group":
            row = self.db.get_group(meta["root_id"], meta["group_name"])
            if not row:
                return
            location = row["path"]
            url = QUrl.fromLocalFile(location)
            exists = Path(location).is_dir()
        else:
            return
        if not exists:
            QMessageBox.warning(self, "无法打开", "对应文件当前不存在，请刷新索引或编辑来源路径。")
            return
        if not QDesktopServices.openUrl(url):
            QMessageBox.warning(self, "无法打开", "Windows 没有成功打开该来源。")

    def open_current(self):
        if self.current_meta:
            self._open_meta(self.current_meta)

    def open_root_settings(self):
        dialog = RootSettingsDialog(self.db, self)
        dialog.exec()
        if dialog.changed:
            self.refresh_all()

    def add_link(self):
        meta = self.current_meta or {}
        target_kind = meta.get("kind")
        if target_kind == "note":
            note = self.db.get_note(meta["id"])
            if not note or not note["available"]:
                QMessageBox.warning(self, "无法连接", "这篇笔记当前不可用。")
                return
            target_title = note["title"]
        elif target_kind == "group" and meta.get("group_name") is not None:
            group = self.db.get_group(meta["root_id"], meta["group_name"])
            if not group:
                QMessageBox.warning(self, "无法连接", "这个目录组当前不可用。")
                return
            target_title = f"{group['title']}（{group['note_count']} 篇笔记整体）"
        else:
            QMessageBox.information(self, "请选择目标", "请先选择一篇笔记或一个具体目录组。")
            return
        dialog = LinkDialog(target_title, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        spec, locator, comment = dialog.values()
        try:
            existing_source = self.db.find_source_by_location(spec["location"])
            if existing_source:
                existing_link = (
                    self.db.get_link_between(note["id"], existing_source["id"])
                    if target_kind == "note"
                    else self.db.get_group_link_between(
                        group["root_id"], group["group_name"], existing_source["id"]
                    )
                )
                if existing_link and not self._confirm_link_update(target_kind):
                    return
            save = (
                self.db.save_link_with_source(
                    note["id"],
                    spec["location"],
                    spec["title"],
                    "",
                    locator,
                    comment,
                )
                if target_kind == "note"
                else self.db.save_group_link_with_source(
                    group["root_id"],
                    group["group_name"],
                    spec["location"],
                    spec["title"],
                    "",
                    locator,
                    comment,
                )
            )
            source_id, link_id = save
        except ValueError as error:
            QMessageBox.warning(self, "无法保存", str(error))
            return
        self._reload_sources()
        self._reload_groups()
        if target_kind == "note":
            self._show_note_focus(note["id"])
        else:
            self._show_group_focus(group["root_id"], group["group_name"])
        self._inspect_meta(
            {
                "kind": "source",
                "id": source_id,
                "link_id": link_id,
                "link_kind": target_kind,
            }
        )
        self.statusBar().showMessage("目录整体连接已保存" if target_kind == "group" else "单篇连接已保存")

    def _confirm_link_update(self, target_kind: str) -> bool:
        return QMessageBox.question(
            self,
            "连接已存在",
            ("这个目录整体" if target_kind == "group" else "这篇笔记")
            + "已经连接该来源。是否用当前页码和备注更新它？",
        ) == QMessageBox.StandardButton.Yes

    def edit_source(self):
        meta = self.current_meta or {}
        if meta.get("kind") != "source":
            return
        source = self.db.get_source(meta["id"])
        dialog = SourceDialog(self, source)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.db.update_source(source["id"], *dialog.values())
        except ValueError as error:
            QMessageBox.warning(self, "无法保存", str(error))
            return
        self._reload_sources()
        self._show_source_focus(source["id"])

    def delete_source(self):
        meta = self.current_meta or {}
        if meta.get("kind") != "source":
            return
        source = self.db.get_source(meta["id"])
        if not source:
            return
        count = self.db.count_links_for_source(source["id"])
        if QMessageBox.question(
            self,
            "删除来源记录",
            f"确定删除“{source['title']}”及其 {count} 条连接吗？\n\n实际文件不会被删除。",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.db.delete_source(source["id"])
        self.current_meta = None
        self._reload_sources()
        self._reload_groups()
        self.show_overview()

    def edit_link(self):
        meta = self.current_meta or {}
        link_kind = meta.get("link_kind", "note")
        link = (
            self.db.get_group_link(meta.get("link_id"))
            if meta.get("link_id") and link_kind == "group"
            else self.db.get_link(meta.get("link_id")) if meta.get("link_id") else None
        )
        if not link:
            return
        dialog = LinkEditDialog(self, link["locator"], link["comment"])
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if link_kind == "group":
            self.db.save_group_link(
                link["root_id"], link["group_name"], link["source_id"], *dialog.values()
            )
            self._show_group_focus(link["root_id"], link["group_name"])
        else:
            self.db.save_link(link["note_id"], link["source_id"], *dialog.values())
            self._show_note_focus(link["note_id"])
        self._inspect_meta(
            {
                "kind": "source",
                "id": link["source_id"],
                "link_id": link["id"],
                "link_kind": link_kind,
            }
        )

    def delete_link(self):
        meta = self.current_meta or {}
        link_kind = meta.get("link_kind", "note")
        link = (
            self.db.get_group_link(meta.get("link_id"))
            if meta.get("link_id") and link_kind == "group"
            else self.db.get_link(meta.get("link_id")) if meta.get("link_id") else None
        )
        if not link:
            return
        if QMessageBox.question(
            self,
            "解除连接",
            "确定解除这条连接吗？笔记、来源记录和实际文件都会保留。",
        ) != QMessageBox.StandardButton.Yes:
            return
        if link_kind == "group":
            self.db.delete_group_link(link["id"])
            self._show_group_focus(link["root_id"], link["group_name"])
        else:
            self.db.delete_link(link["id"])
            self._show_note_focus(link["note_id"])
        self._reload_groups()

    def closeEvent(self, event):
        if self.owns_db:
            self.db.close()
        super().closeEvent(event)


STYLE = """
QWidget { font-family: "Microsoft YaHei UI"; font-size: 13px; color: #202939; }
QMainWindow, QDialog { background: #f4f6f9; }
QToolBar { background: #ffffff; border: none; border-bottom: 1px solid #dce2ea; spacing: 5px; padding: 6px; }
QToolButton, QPushButton { background: #ffffff; border: 1px solid #cfd7e3; border-radius: 7px; padding: 7px 12px; }
QToolButton:hover, QPushButton:hover { border-color: #315efb; color: #234ee8; }
QToolButton:pressed, QPushButton:pressed { background: #edf2ff; }
QLineEdit, QPlainTextEdit, QListWidget, QTreeWidget { background: #ffffff; border: 1px solid #d8dfe8; border-radius: 7px; padding: 5px; }
QListWidget::item, QTreeWidget::item { padding: 6px; border-radius: 5px; }
QListWidget::item:selected, QTreeWidget::item:selected { background: #dfe8ff; color: #172033; }
QTabWidget::pane { border: 1px solid #dce2ea; background: #f8fafc; }
QTabBar::tab { background: #e9edf3; padding: 8px 14px; }
QTabBar::tab:selected { background: #ffffff; color: #234ee8; }
QGroupBox { background: #ffffff; border: 1px solid #dce2ea; border-radius: 9px; margin-top: 9px; padding-top: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
QLabel#panelTitle, QLabel#dialogTitle { font-size: 18px; font-weight: 700; color: #172033; }
QLabel#notice { color: #5b6780; background: #eef3ff; border-radius: 6px; padding: 8px; }
QStatusBar { background: #ffffff; border-top: 1px solid #dce2ea; }
"""


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("AllConnect")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    db = Database(DEFAULT_DB_PATH)
    db.seed_default_roots()
    window = MainWindow(db)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
