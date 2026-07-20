# -*- coding: utf-8 -*-
"""
图片合成工具 - Image Merger Pro
功能：粘贴图片、调整顺序、合成保存、自动复制到剪贴板

使用说明：
  1. Ctrl+V 或点击"粘贴"按钮，从剪贴板粘贴图片
  2. 使用上移/下移按钮调整图片顺序
  3. 点击"合成"按钮合并所有图片
  4. 合成后自动保存到指定文件夹并复制到剪贴板
"""

import sys
import os
from pathlib import Path

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QScrollArea, QFileDialog, QFrame,
    QMessageBox, QShortcut, QSizePolicy, QListWidget,
    QListWidgetItem, QToolBar, QStatusBar, QSplitter,
    QAbstractItemView, QButtonGroup, QToolButton,
    QMenu, QAction, QDialog, QCheckBox, QStackedWidget,
    QSystemTrayIcon
)
from PyQt5.QtCore import Qt, QSize, QMimeData, pyqtSignal, QByteArray, QDataStream, QIODevice, QPoint, QRect, QTimer, QBuffer
from PyQt5.QtGui import (
    QPixmap, QImage, QClipboard, QPalette, QKeySequence, QFont, QColor,
    QDrag, QPainter, QBrush, QPen, QIcon, QMovie, QLinearGradient,
    QFontDatabase, QDesktopServices
)

from PIL import Image
# PIL 版本兼容：新版本将常量移到了 Image.Resampling
try:
    PIL_RESAMPLE = Image.Resampling.LANCZOS
except AttributeError:
    PIL_RESAMPLE = Image.LANCZOS
import io

# ============================================================
# Windows 拖放兼容性（管理员模式 UIPI + OLE 初始化）
# ============================================================
if sys.platform == 'win32':
    import ctypes
    # 允许从低权限进程（如资源管理器）拖放文件到管理员窗口
    # ChangeWindowMessageFilter 在 Win10+ 已标记为弃用但仍有效
    try:
        ctypes.windll.user32.ChangeWindowMessageFilter(0x0233, 1)  # WM_DROPFILES
        ctypes.windll.user32.ChangeWindowMessageFilter(0x0049, 1)  # WM_COPYGLOBALDATA
    except Exception:
        pass


# ============================================================
# 拖拽排序支持的列表控件
# ============================================================
class DragListWidget(QListWidget):
    """支持内部拖拽排序 + 外部文件拖入的列表控件"""

    orderChanged = pyqtSignal()

    # 支持的图片扩展名（供主窗口使用）
    IMAGE_EXTENSIONS = frozenset({
        '.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp', '.tiff', '.tif', '.bmp'
    })

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setSpacing(4)
        self.setAutoScroll(True)
        self.setAutoScrollMargin(20)
        # 确保 viewport 也接受拖放（QAbstractScrollArea 的 viewport 可能默认拒绝）
        self.viewport().setAcceptDrops(True)
        # 强制 viewport 持有独立 HWND，确保 Windows OLE 拖放正确注册
        self.viewport().setAttribute(Qt.WA_NativeWindow, True)
        self.setStyleSheet("""
            QListWidget {
                border: none;
                background: #f5f5f5;
                outline: none;
            }
            QListWidget::item {
                border: none;
                background: transparent;
            }
            QListWidget::item:selected {
                background: transparent;
            }
            QListWidget::drop-indicator {
                border: none;
                border-top: 3px solid #4096ff;
                width: 100%;
            }
        """)

    # ---------- 拖放事件处理 ----------
    # QAbstractScrollArea 的 viewportEvent 会调用 QListWidget 上的这些虚方法，
    # 所以在此重写即可捕获所有拖放事件。

    def dragEnterEvent(self, event):
        """外部文件拖入由 MainWindow 处理，此处仅内部排序"""
        if event.mimeData().hasUrls():
            event.ignore()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.ignore()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            event.ignore()
            return
        super().dropEvent(event)
        self.orderChanged.emit()
        current = self.currentItem()
        if current:
            self.scrollToItem(current, QAbstractItemView.EnsureVisible)

    # ---------- 自定义拖拽外观（手机图标风格） ----------
    # 注：不重写 startDrag，使用 Qt 默认拖拽外观以保证 InternalMove 正常工作。
    # 视觉反馈通过 drop-indicator 样式和下放后的 _highlight_item 动画实现。


# ============================================================
# 单个图片项组件
# ============================================================
class ImageItemWidget(QFrame):
    """显示单个图片信息的卡片组件"""

    removeRequested = pyqtSignal(object)
    moveUpRequested = pyqtSignal(object)
    moveDownRequested = pyqtSignal(object)
    previewRequested = pyqtSignal(object)

    def __init__(self, pil_image, index=0, parent=None):
        super().__init__(parent)
        self.pil_image = pil_image
        self.index = index
        self.setup_ui()
        self.setFixedHeight(120)

    def setup_ui(self):
        self.setFrameShape(QFrame.StyledPanel)
        self.setFrameShadow(QFrame.Raised)
        self.setStyleSheet("""
            ImageItemWidget {
                background: white;
                border: 1px solid #ddd;
                border-radius: 6px;
            }
            ImageItemWidget:hover {
                border-color: #4096ff;
                background: #fafafa;
            }
            QPushButton {
                border: none;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #e6f4ff;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        # 序号
        self.index_label = QLabel(f"#{self.index + 1}")
        self.index_label.setFixedWidth(30)
        self.index_label.setAlignment(Qt.AlignCenter)
        font = QFont()
        font.setPointSize(11)
        font.setBold(True)
        self.index_label.setFont(font)
        self.index_label.setStyleSheet("color: #4096ff;")

        # 缩略图
        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(100, 100)
        self.thumb_label.setAlignment(Qt.AlignCenter)
        self.thumb_label.setStyleSheet("""
            QLabel {
                background: #f0f0f0;
                border: 1px solid #e8e8e8;
                border-radius: 4px;
            }
        """)
        self.update_thumbnail()
        self.thumb_label.mousePressEvent = self._on_thumb_click
        self.thumb_label.setCursor(Qt.PointingHandCursor)

        # 图片信息
        info_layout = QVBoxLayout()
        info_layout.setSpacing(4)

        # 文件名/来源
        self.name_label = QLabel(self._get_image_name())
        self.name_label.setFont(QFont("Microsoft YaHei UI", 9))
        self.name_label.setStyleSheet("color: #333;")

        # 尺寸信息
        w, h = self.pil_image.size
        self.size_label = QLabel(f"尺寸: {w} × {h} px")
        self.size_label.setFont(QFont("Microsoft YaHei UI", 8))
        self.size_label.setStyleSheet("color: #888;")

        info_layout.addWidget(self.name_label)
        info_layout.addWidget(self.size_label)
        info_layout.addStretch()

        # 操作按钮
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(4)

        self.btn_up = QPushButton("↑ 上移")
        self.btn_up.setFixedWidth(70)
        self.btn_up.setStyleSheet("""
            QPushButton { background: #f0f5ff; color: #4096ff; border: 1px solid #adc6ff; }
            QPushButton:hover { background: #d6e4ff; }
        """)
        self.btn_up.clicked.connect(lambda: self.moveUpRequested.emit(self.pil_image))

        self.btn_down = QPushButton("↓ 下移")
        self.btn_down.setFixedWidth(70)
        self.btn_down.setStyleSheet("""
            QPushButton { background: #f0f5ff; color: #4096ff; border: 1px solid #adc6ff; }
            QPushButton:hover { background: #d6e4ff; }
        """)
        self.btn_down.clicked.connect(lambda: self.moveDownRequested.emit(self.pil_image))

        self.btn_delete = QPushButton("× 删除")
        self.btn_delete.setFixedWidth(70)
        self.btn_delete.setStyleSheet("""
            QPushButton { background: #fff2f0; color: #ff4d4f; border: 1px solid #ffccc7; }
            QPushButton:hover { background: #ffd6d6; }
        """)
        self.btn_delete.clicked.connect(lambda: self.removeRequested.emit(self.pil_image))

        btn_layout.addWidget(self.btn_up)
        btn_layout.addWidget(self.btn_down)
        btn_layout.addWidget(self.btn_delete)

        layout.addWidget(self.index_label)
        layout.addWidget(self.thumb_label)
        layout.addLayout(info_layout, 1)
        layout.addLayout(btn_layout)

    def _get_image_name(self):
        """获取图片的显示名称"""
        name = getattr(self.pil_image, "_filename", None)
        if name:
            return name
        return "剪贴板图片"

    def update_thumbnail(self):
        """更新缩略图显示"""
        pil_copy = self.pil_image.copy()
        pil_copy.thumbnail((100, 100), PIL_RESAMPLE)
        qimage = self._pil_to_qimage(pil_copy)
        pixmap = QPixmap.fromImage(qimage)
        self.thumb_label.setPixmap(pixmap)

    def update_index(self, new_index):
        """更新序号"""
        self.index = new_index
        self.index_label.setText(f"#{new_index + 1}")

    def _on_thumb_click(self, event):
        """点击缩略图时请求预览原图"""
        self.previewRequested.emit(self.pil_image)

    @staticmethod
    def _pil_to_qimage(pil_img):
        """PIL Image → QImage (通过 PNG 缓冲区安全转换)"""
        buffer = io.BytesIO()
        pil_img.save(buffer, "PNG", compress_level=0)
        buffer.seek(0)
        return QImage.fromData(buffer.read())


# ============================================================
# 主窗口
# ============================================================
class ImageMergerWindow(QMainWindow):
    """主窗口"""

    def __init__(self):
        super().__init__()
        self.image_data = []        # 仅存 PIL Image 对象，不存 widget 引用
        self.output_dir = self._get_default_output_dir()
        self.init_ui()
        self.setup_shortcuts()

    def _get_default_output_dir(self):
        """获取默认输出目录：系统图片文件夹下的 ImageMerger 子目录"""
        pictures = str(Path.home() / "Pictures" / "ImageMerger")
        os.makedirs(pictures, exist_ok=True)
        return pictures

    def init_ui(self):
        self.setWindowTitle("图片合成工具 - Image Merger Pro")
        self.setMinimumSize(800, 600)
        self.setStyleSheet("""
            QMainWindow {
                background: #f0f2f5;
            }
            QToolBar {
                background: white;
                border-bottom: 1px solid #e8e8e8;
                padding: 6px 12px;
                spacing: 8px;
            }
            QToolBar QPushButton, QToolButton {
                border: 1px solid #d9d9d9;
                border-radius: 4px;
                padding: 6px 14px;
                background: white;
                font-size: 13px;
                color: #333;
            }
            QToolBar QPushButton:hover, QToolButton:hover {
                border-color: #4096ff;
                color: #4096ff;
                background: #f0f5ff;
            }
            QStatusBar {
                background: white;
                border-top: 1px solid #e8e8e8;
                font-size: 12px;
                color: #666;
            }
            QLabel#header_label {
                font-size: 14px;
                font-weight: bold;
                color: #333;
            }
        """)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ========== 顶部工具栏 ==========
        toolbar = QToolBar()
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.TopToolBarArea, toolbar)

        # 粘贴按钮
        self.btn_paste = QPushButton("📋 粘贴图片 (Ctrl+V)")
        self.btn_paste.clicked.connect(self.paste_from_clipboard)
        toolbar.addWidget(self.btn_paste)

        # 清空所有
        self.btn_clear = QPushButton("🗑 清空全部")
        self.btn_clear.setStyleSheet("color: #ff4d4f; border-color: #ffccc7;")
        self.btn_clear.clicked.connect(self.clear_all)
        toolbar.addWidget(self.btn_clear)

        toolbar.addSeparator()

        # 输出目录选择
        self.dir_label = QLabel(f"输出目录: {self.output_dir}")
        self.dir_label.setStyleSheet("font-size: 12px; color: #666; padding: 0 8px;")
        self.dir_label.setWordWrap(True)
        toolbar.addWidget(self.dir_label)

        self.btn_browse = QPushButton("浏览...")
        self.btn_browse.clicked.connect(self.select_output_dir)
        toolbar.addWidget(self.btn_browse)

        toolbar.addSeparator()

        # 合成按钮
        self.btn_merge = QPushButton("✨ 合成并保存")
        self.btn_merge.setStyleSheet("""
            QPushButton {
                background: #4096ff;
                color: white;
                border: none;
                padding: 6px 24px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: #1677ff;
            }
            QPushButton:disabled {
                background: #ccc;
                color: #999;
            }
        """)
        self.btn_merge.clicked.connect(self.merge_images)
        toolbar.addWidget(self.btn_merge)

        # 弹性空间，将退出按钮推到右侧
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        toolbar.addWidget(spacer)

        # 退出按钮
        self.btn_exit = QPushButton("✕ 退出程序")
        self.btn_exit.setStyleSheet("""
            QPushButton {
                color: #ff4d4f;
                border-color: #ffccc7;
            }
            QPushButton:hover {
                background: #fff2f0;
            }
        """)
        self.btn_exit.clicked.connect(self._quit_app)
        toolbar.addWidget(self.btn_exit)

        # ========== 中央图片列表 ==========
        # 提示文字
        self.header_label = QLabel("已添加 0 张图片 (拖拽可排序)")
        self.header_label.setObjectName("header_label")
        self.header_label.setStyleSheet("padding: 10px 16px 4px 16px;")

        # 图片列表
        self.list_widget = DragListWidget()
        self.list_widget.orderChanged.connect(self.on_order_changed)

        # 空状态提示
        self.empty_label = QLabel(
            "暂无图片\n\n"
            "按 Ctrl+V 或点击上方「粘贴图片」按钮添加图片"
        )
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setStyleSheet("""
            color: #bbb;
            font-size: 16px;
            padding: 60px;
        """)

        # 使用 stacked widget 切换空状态和列表
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty_label)    # index 0
        self.stack.addWidget(self.list_widget)     # index 1
        self.stack.setCurrentIndex(0)

        main_layout.addWidget(self.header_label)
        main_layout.addWidget(self.stack, 1)

        # ========== 状态栏 ==========
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪 - 按 Ctrl+V 粘贴图片")

        # ========== 全局拖放 ==========
        # 在 MainWindow 级别处理外部文件拖入（QAbstractScrollArea viewport
        # 在 Windows 上可能不转发拖放事件到 QListWidget 的虚方法）
        self.setAcceptDrops(True)

        # ========== 系统托盘 ==========
        self.tray_icon = None
        self._setup_tray_icon()

        # 同步初始界面状态（合成按钮默认禁用）
        self._update_ui_state()

    def _setup_tray_icon(self):
        """创建系统托盘图标和右键菜单"""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        # 创建一个简单的图标（蓝色图片图标）
        icon_pix = QPixmap(32, 32)
        icon_pix.fill(Qt.transparent)
        painter = QPainter(icon_pix)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor("#4096ff"))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(4, 2, 24, 28, 4, 4)
        painter.setBrush(QColor("white"))
        painter.drawRoundedRect(8, 8, 16, 4, 2, 2)
        painter.drawRoundedRect(8, 15, 10, 3, 2, 2)
        painter.end()

        self.tray_icon = QSystemTrayIcon(QIcon(icon_pix), self)
        self.tray_icon.setToolTip("图片合成工具")

        # 右键菜单
        tray_menu = QMenu()

        action_show = tray_menu.addAction("显示主窗口")
        action_show.triggered.connect(self._show_window)

        tray_menu.addSeparator()

        action_paste = tray_menu.addAction("粘贴图片")
        action_paste.triggered.connect(self.paste_from_clipboard)

        action_merge = tray_menu.addAction("合成并保存")
        action_merge.triggered.connect(self.merge_images)
        action_merge.setEnabled(False)
        self._tray_merge_action = action_merge

        tray_menu.addSeparator()

        action_quit = tray_menu.addAction("退出程序")
        action_quit.triggered.connect(self._quit_app)

        self.tray_icon.setContextMenu(tray_menu)

        # 双击托盘图标显示窗口
        self.tray_icon.activated.connect(self._on_tray_activated)

        self.tray_icon.show()

    def _on_tray_activated(self, reason):
        """托盘图标被激活"""
        if reason == QSystemTrayIcon.DoubleClick:
            self._show_window()

    def _show_window(self):
        """显示主窗口"""
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _quit_app(self):
        """彻底退出程序"""
        if self.tray_icon:
            self.tray_icon.hide()
        QApplication.quit()

    def closeEvent(self, event):
        """点击关闭按钮时最小化到托盘而不是退出"""
        if self.tray_icon and self.tray_icon.isVisible():
            self.hide()
            event.ignore()
        else:
            event.accept()

    def setup_shortcuts(self):
        """设置快捷键"""
        # Ctrl+V 粘贴
        paste_shortcut = QShortcut(QKeySequence.Paste, self)
        paste_shortcut.activated.connect(self.paste_from_clipboard)

        # Ctrl+Shift+S 合成
        merge_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        merge_shortcut.activated.connect(self.merge_images)

    # ---------- 图片操作 ----------

    def paste_from_clipboard(self):
        """从剪贴板粘贴图片（支持图片数据和文件路径两种模式）"""
        clipboard = QApplication.clipboard()

        # 模式1：直接图片数据
        qimage = clipboard.image()
        if not qimage.isNull():
            try:
                pil_image = self._qimage_to_pil(qimage)
            except Exception as e:
                QMessageBox.warning(self, "粘贴失败", f"无法读取剪贴板图片:\n{e}")
                return
            self.add_image(pil_image)
            self.status_bar.showMessage(
                f"已粘贴图片 ({pil_image.size[0]}×{pil_image.size[1]})", 3000
            )
            return

        # 模式2：文件路径（从 Explorer 复制文件后 Ctrl+V）
        mime = clipboard.mimeData()
        if mime and mime.hasUrls():
            added = 0
            for url in mime.urls():
                if url.isLocalFile():
                    file_path = url.toLocalFile()
                    if self._load_image_from_file(file_path):
                        added += 1
            if added > 0:
                self.status_bar.showMessage(f"已粘贴 {added} 张图片", 3000)
                return

        self.status_bar.showMessage("剪贴板中没有图片", 3000)

    def _load_image_from_file(self, file_path):
        """从文件加载图片，返回是否成功"""
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in DragListWidget.IMAGE_EXTENSIONS:
            return False
        try:
            pil_image = Image.open(file_path)
            pil_image.load()
            pil_image = pil_image.copy()
            pil_image.load()
            pil_image._filename = os.path.basename(file_path)
            self.add_image(pil_image)
            return True
        except Exception as e:
            print(f"加载图片失败: {file_path} - {e}")
            return False

    def _load_images_from_urls(self, urls):
        """从 QUrl 列表加载图片，返回成功数量"""
        added = 0
        for url in urls:
            if url.isLocalFile():
                if self._load_image_from_file(url.toLocalFile()):
                    added += 1
        if added > 0:
            self.status_bar.showMessage(f"已添加 {added} 张图片", 3000)
        return added

    # ---------- MainWindow 级别拖放（覆盖 QListWidget viewport 的局限性）----------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    ext = os.path.splitext(url.toLocalFile())[1].lower()
                    if ext in DragListWidget.IMAGE_EXTENSIONS:
                        event.setDropAction(Qt.CopyAction)
                        event.accept()
                        return
        event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self._load_images_from_urls(event.mimeData().urls())
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def add_image(self, pil_image):
        """添加一张图片到列表"""
        self.image_data.append(pil_image)
        self._rebuild_list()

    def _on_external_files_dropped(self, urls):
        """处理从外部拖入的图片文件（委托给 _load_images_from_urls）"""
        self._load_images_from_urls(urls)

    def remove_image(self, pil_image):
        """删除某张图片"""
        for i, img in enumerate(self.image_data):
            if img is pil_image:
                self.image_data.pop(i)
                self._rebuild_list()
                self.status_bar.showMessage(f"已删除图片 #{i + 1}", 2000)
                break

    def move_image_up(self, pil_image):
        """上移图片"""
        for i, img in enumerate(self.image_data):
            if img is pil_image and i > 0:
                self.image_data[i], self.image_data[i - 1] = self.image_data[i - 1], self.image_data[i]
                self._rebuild_list()
                self.list_widget.scrollToItem(self.list_widget.item(i - 1), QAbstractItemView.EnsureVisible)
                self._highlight_item(self.list_widget.item(i - 1))
                self.status_bar.showMessage("已上移", 2000)
                break

    def move_image_down(self, pil_image):
        """下移图片"""
        for i, img in enumerate(self.image_data):
            if img is pil_image and i < len(self.image_data) - 1:
                self.image_data[i], self.image_data[i + 1] = self.image_data[i + 1], self.image_data[i]
                self._rebuild_list()
                self.list_widget.scrollToItem(self.list_widget.item(i + 1), QAbstractItemView.EnsureVisible)
                self._highlight_item(self.list_widget.item(i + 1))
                self.status_bar.showMessage("已下移", 2000)
                break

    def clear_all(self):
        """清空所有图片"""
        if not self.image_data:
            return
        reply = QMessageBox.question(
            self, "确认清空", "确定要清空所有图片吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        self.image_data.clear()
        self._rebuild_list()
        self.status_bar.showMessage("已清空所有图片", 2000)

    def on_order_changed(self):
        """拖拽排序后：从 item.data 读取新顺序，重建 image_data，刷新列表"""
        count = self.list_widget.count()
        if count == 0 or count != len(self.image_data):
            self._rebuild_list()
            return

        # 从 item.data(Qt.UserRole) 读取新顺序（不依赖 widget，widget 可能已分离）
        new_indices = []
        for i in range(count):
            item = self.list_widget.item(i)
            if item is None:
                self._rebuild_list()
                return
            idx = item.data(Qt.UserRole)
            if idx is None or idx < 0 or idx >= len(self.image_data):
                self._rebuild_list()
                return
            new_indices.append(idx)

        # 按新索引重排 image_data
        self.image_data = [self.image_data[idx] for idx in new_indices]

        # 重建列表以修复 widget 关联（InternalMove 可能分离 widget）
        self._rebuild_list()

    def _rebuild_list(self):
        """完全重建列表（先销毁所有 widget，再根据 image_data 新建）"""
        self.list_widget.clear()

        for i, pil_img in enumerate(self.image_data):
            widget = ImageItemWidget(pil_img, index=i)
            widget.removeRequested.connect(self.remove_image)
            widget.moveUpRequested.connect(self.move_image_up)
            widget.moveDownRequested.connect(self.move_image_down)
            widget.previewRequested.connect(self._show_preview)

            item = QListWidgetItem()
            item.setSizeHint(widget.sizeHint())
            item.setData(Qt.UserRole, i)  # 保存索引用于拖拽后顺序重排
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, widget)

        self._renumber()
        self._update_ui_state()

    def _renumber(self):
        """重新编号"""
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            widget = self.list_widget.itemWidget(item)
            if widget:
                widget.update_index(i)

    def _highlight_item(self, item):
        """对指定条目做闪烁高亮动画"""
        widget = self.list_widget.itemWidget(item)
        if not widget:
            return
        original_bg = widget.styleSheet()
        widget.setStyleSheet(original_bg + """
            ImageItemWidget {
                border: 2px solid #4096ff;
                background: #e6f4ff;
            }
        """)
        from PyQt5 import sip
        def restore():
            # 检查 C++ 对象是否已被销毁（_rebuild_list 可能已清除）
            if not sip.isdeleted(widget):
                widget.setStyleSheet(original_bg)
        QTimer.singleShot(400, restore)

    def _update_ui_state(self):
        """更新界面状态"""
        count = len(self.image_data)
        self.header_label.setText(f"已添加 {count} 张图片 (拖拽可排序)")
        enabled = count >= 2
        self.btn_merge.setEnabled(enabled)
        if hasattr(self, '_tray_merge_action'):
            self._tray_merge_action.setEnabled(enabled)

        if count == 0:
            self.stack.setCurrentIndex(0)
        else:
            self.stack.setCurrentIndex(1)

    # ---------- 输出目录 ----------

    def select_output_dir(self):
        """选择输出目录"""
        dir_path = QFileDialog.getExistingDirectory(
            self, "选择输出文件夹", self.output_dir
        )
        if dir_path:
            self.output_dir = dir_path
            self.dir_label.setText(f"输出目录: {self.output_dir}")
            self.status_bar.showMessage(f"输出目录已更改: {self.output_dir}", 3000)

    # ---------- 图片预览 ----------

    def _show_preview(self, pil_image):
        """显示图片预览（复用窗口，不反复重建）"""
        if hasattr(self, '_preview_dialog') and self._preview_dialog is not None:
            dlg = self._preview_dialog
            if not dlg.isVisible():
                dlg.update_image(pil_image)
                dlg.show()
            else:
                # 同一张图则激活窗口，不同图才更新
                if dlg.pil_image is not pil_image:
                    dlg.update_image(pil_image)
                dlg.raise_()
                dlg.activateWindow()
        else:
            self._preview_dialog = PreviewDialog(pil_image, self)
            self._preview_dialog.show()

    # ---------- 合成操作 ----------

    def merge_images(self):
        """合成所有图片"""
        if len(self.image_data) < 2:
            QMessageBox.information(self, "提示", "请至少添加 2 张图片")
            return

        # 收集 PIL 图片
        pil_images = list(self.image_data)

        self.status_bar.showMessage("正在合成图片...")
        QApplication.processEvents()

        try:
            result_image = self._merge(pil_images)
        except Exception as e:
            QMessageBox.critical(self, "合成失败", f"图片合成过程中出错:\n{e}")
            self.status_bar.showMessage("合成失败", 3000)
            return

        # 保存到文件
        save_path = self._save_result(result_image)
        if not save_path:
            return

        # 复制到剪贴板
        self._copy_to_clipboard(result_image)

        # 状态栏提示
        size_str = f"{result_image.size[0]}×{result_image.size[1]}"
        file_size = self._get_file_size(save_path)
        self.status_bar.showMessage(
            f"合成完成: {os.path.basename(save_path)} ({size_str}, {file_size})", 5000
        )

    def _merge(self, images):
        """
        合成图片逻辑：
        1. 找到最高（最长）的图片
        2. 以该图片的宽度为标准宽度
        3. 将所有图片缩放到相同宽度，保持宽高比
        4. 垂直堆叠
        """
        # 找到最高的图片
        max_height_img = max(images, key=lambda img: img.size[1])
        target_width = max_height_img.size[0]

        # 缩放所有图片到目标宽度
        resized = []
        for img in images:
            if img.size[0] == target_width:
                resized.append(img)
            else:
                # 按比例缩放到目标宽度
                ratio = target_width / img.size[0]
                new_height = int(img.size[1] * ratio)
                resized_img = img.resize((target_width, new_height), PIL_RESAMPLE)
                resized.append(resized_img)

        # 计算总高度
        total_height = sum(img.size[1] for img in resized)

        # 创建空白画布
        max_width = max(img.size[0] for img in resized)
        canvas = Image.new("RGB", (max_width, total_height), (255, 255, 255))

        # 垂直堆叠
        y_offset = 0
        for img in resized:
            # 居中粘贴（如果图片宽度小于画布宽度）
            x_offset = (max_width - img.size[0]) // 2
            if img.mode == "RGBA":
                # 如果有透明通道，使用白色背景合成
                temp = Image.new("RGB", img.size, (255, 255, 255))
                temp.paste(img, (0, 0), img)
                canvas.paste(temp, (x_offset, y_offset))
            else:
                canvas.paste(img, (x_offset, y_offset))
            y_offset += img.size[1]

        return canvas

    def _save_result(self, pil_image):
        """保存合成结果"""
        # 生成文件名
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"合成图片_{timestamp}.png"
        save_path = os.path.join(self.output_dir, filename)

        # 确保目录存在
        os.makedirs(self.output_dir, exist_ok=True)

        # 保存
        pil_image.save(save_path, "PNG")
        return save_path

    def _copy_to_clipboard(self, pil_image):
        """将图片复制到剪贴板"""
        qimage = self._pil_to_qimage(pil_image)
        clipboard = QApplication.clipboard()
        clipboard.setImage(qimage)

    @staticmethod
    def _qimage_to_pil(qimage):
        """QImage → PIL Image (通过 PNG 缓冲区安全转换)"""
        buffer = QByteArray()
        buf = QBuffer(buffer)
        buf.open(QIODevice.WriteOnly)
        qimage.save(buf, "PNG")
        buf.close()
        return Image.open(io.BytesIO(bytes(buffer)))

    @staticmethod
    def _pil_to_qimage(pil_img):
        """PIL Image → QImage (通过 PNG 缓冲区安全转换)"""
        buffer = io.BytesIO()
        pil_img.save(buffer, "PNG", compress_level=0)
        buffer.seek(0)
        return QImage.fromData(buffer.read())

    @staticmethod
    def _get_file_size(filepath):
        """获取文件可读大小"""
        size = os.path.getsize(filepath)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"


# ============================================================
# 图片预览弹窗
# ============================================================
class PreviewDialog(QDialog):
    """图片预览窗口，可调整大小、图片自适应、点击/Esc/标题栏关闭（复用，不销毁）"""

    def __init__(self, pil_image, parent=None):
        super().__init__(parent)
        self.pil_image = pil_image
        self.setWindowTitle("图片预览 - 点击图片关闭 或 按 Esc")
        self.setMinimumSize(300, 200)

        # 屏幕尺寸的 75% 作为初始窗口大小
        screen = QApplication.primaryScreen().size()
        init_w = int(screen.width() * 0.75)
        init_h = int(screen.height() * 0.75)
        self.resize(init_w, init_h)

        # 图片展示区域（带滚动条，防止图片超出窗口）
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setStyleSheet("QScrollArea { background: #1a1a1a; border: none; }")

        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setCursor(Qt.PointingHandCursor)
        self.image_label.setStyleSheet("background: transparent;")
        # 点击图片关闭（隐藏）
        self.image_label.mousePressEvent = lambda e: self._do_close()
        # Esc 关闭
        QShortcut(Qt.Key_Escape, self).activated.connect(self._do_close)

        self.scroll.setWidget(self.image_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.scroll)

        # 底部提示条
        hint = QLabel("点击图片或按 Esc 关闭")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet("""
            background: #2a2a2a;
            color: #999;
            font-size: 12px;
            padding: 4px;
        """)
        layout.addWidget(hint)

        # 初始渲染图片
        self._update_pixmap()

        # 窗口大小变化时重新缩放图片
        self.resizeEvent = self._on_resize

        # 窗口居中
        center = QApplication.primaryScreen().availableGeometry().center()
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

    def update_image(self, pil_image):
        """更新显示的图片（复用窗口，不重建）"""
        self.pil_image = pil_image
        self._update_pixmap()

    def _do_close(self):
        """关闭时隐藏而非销毁（窗口可复用）"""
        self.hide()

    def closeEvent(self, event):
        """标题栏关闭按钮：隐藏而非销毁"""
        self.hide()
        event.ignore()

    def _update_pixmap(self):
        """根据当前窗口大小渲染图片"""
        if not hasattr(self, 'image_label') or not self.image_label:
            return
        # 留出底部提示条和边距
        usable_w = self.scroll.viewport().width() - 10
        usable_h = self.scroll.viewport().height() - 10
        if usable_w < 50 or usable_h < 50:
            return
        qimage = ImageItemWidget._pil_to_qimage(self.pil_image)
        pixmap = QPixmap.fromImage(qimage)
        if pixmap.width() > usable_w or pixmap.height() > usable_h:
            pixmap = pixmap.scaled(usable_w, usable_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.image_label.setPixmap(pixmap)

    def _on_resize(self, event):
        """窗口大小变化时重绘图片"""
        self._update_pixmap()
        QDialog.resizeEvent(self, event)


# ============================================================
# 程序入口
# ============================================================
def main():
    # 高 DPI 支持
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # 设置字体
    font = QFont("Microsoft YaHei UI", 9)
    app.setFont(font)

    window = ImageMergerWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
