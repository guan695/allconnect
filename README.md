# AllConnect

> A local-first desktop knowledge graph for connecting Markdown notes to papers, books, PDFs, and files — manually, accurately, and without uploading your knowledge base.

[![Tests](https://github.com/guan695/allconnect/actions/workflows/tests.yml/badge.svg)](https://github.com/guan695/allconnect/actions/workflows/tests.yml)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Qt](https://img.shields.io/badge/GUI-PySide6-41CD52?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

AllConnect 是一个本地运行的桌面来源连接器：把 Markdown 笔记、目录组和论文/PDF/书籍文件连成一张可视化关系图。所有连接都由你亲自确认，数据保存在本机 SQLite 中，不上传笔记内容。

## Why AllConnect?

Research notes often outlive the browser tab where they started. AllConnect keeps the trail visible:

- **Manual by design** — no filename matching, no “smart” guesses, no accidental links.
- **Note-level and folder-level links** — connect one note, or connect an entire subject folder such as “Linear Algebra” to one textbook.
- **Local-first** — Markdown stays where it is; PDFs and files open with the operating system’s default application.
- **Focused graph** — the canvas shows only objects that already have a relationship, so large note collections stay readable.
- **Lightweight** — Python, PySide6, and SQLite; no server, account, cloud database, or web app.

## 适合谁

适合用 Markdown 做学习笔记、论文阅读记录、课程整理和研究资料管理的人。尤其适合这种关系：

```text
线性代数（10 篇笔记） ──整体来源──> 线性代数教材.pdf
特征值与特征向量.md ──第 42 页──> 线性代数教材.pdf
```

## Quick start

### Windows

1. Clone or download this repository.
2. Double-click `安装依赖.bat` once.
3. Double-click `启动 AllConnect.vbs`.
4. Open `目录设置` and choose the folders that contain your Markdown notes.
5. Select a note or a concrete subfolder, click `手动连接`, choose a local file, and save the relationship.

The first launch suggests:

- `F:\my_workspace\study_note`
- `F:\my_workspace\精读论文\notes`

The app never scans or imports the temporary workspace `F:\codex_workspace\try_sth\notes`.

### From a terminal

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe allconnect.py
```

## Data and privacy

- Notes and source files are never moved, edited, or deleted by AllConnect.
- Relationships are stored locally in `data\allconnect.sqlite3`.
- `data/` and `.venv/` are intentionally ignored by Git, so personal paths and runtime files do not enter commits.
- Deleting a relationship removes only the database relationship, not the actual file.

## Design principles

AllConnect deliberately avoids automatic linking. A relationship is useful only when it is trustworthy. The app therefore keeps the workflow short: choose a note or folder, choose a local file, add an optional page/section and note, save.

## Development

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest -v
```

The test suite covers manual-only linking, folder-level relationships, database migration, Chinese paths, missing files, duplicate titles, graph bounds, and the Qt window smoke test.

## Roadmap

- [x] Manual note-to-source relationships
- [x] Folder-level relationships
- [x] Local SQLite persistence
- [x] Focused relationship graph
- [ ] Optional export/import for backup and migration

Contributions and small UX improvements are welcome. See [LICENSE](LICENSE).
