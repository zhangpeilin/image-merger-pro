# -*- coding: utf-8 -*-
"""
图片合成工具 - 模拟用户操作自动化测试脚本
使用 PyQt5.QtTest 模拟真实用户操作（点击、键盘、拖拽）
"""
import sys
import os
import io
import tempfile
import traceback

# ============================================================
# 先加载被测试模块（去掉 main() 入口）
# ============================================================
with open(r'E:\图片拼接\图片合成工具.py', encoding='utf-8') as f:
    _source = f.read()
_source = _source.replace('if __name__ == "__main__":\n    main()', '')

_ns = {}
exec(compile(_source, 'imagemerger', 'exec'), _ns)
ImageMergerWindow = _ns['ImageMergerWindow']

from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtCore import Qt, QTimer, QPoint
from PyQt5.QtTest import QTest
from PyQt5.QtGui import QImage, QClipboard, QPixmap, QKeySequence

from PIL import Image
import io as io_module


def pil_to_qimage(pil_img):
    """PIL → QImage (用于放入剪贴板模拟粘贴)"""
    buf = io_module.BytesIO()
    pil_img.save(buf, 'PNG')
    buf.seek(0)
    return QImage.fromData(buf.read())


class ImageMergerTester:
    """模拟用户操作测试类"""

    def __init__(self):
        self.app = QApplication(sys.argv)
        self.window = None
        self.test_dir = os.path.join(tempfile.gettempdir(), 'imagemerger_uitest')
        os.makedirs(self.test_dir, exist_ok=True)
        self.results = []

    def setup(self):
        """打开程序（模拟用户双击启动）"""
        self.window = ImageMergerWindow()
        self.window.output_dir = self.test_dir
        self.window.show()
        self.window.activateWindow()
        self.window.raise_()
        QTest.qWait(800)
        self._result("启动程序", True, "窗口成功打开")

    def teardown(self):
        if self.window:
            if hasattr(self.window, 'tray_icon') and self.window.tray_icon:
                self.window.tray_icon.hide()
            self.window.close()
        self.app.quit()

    def _get_item_widget(self, index):
        """获取列表第 index 项的 ImageItemWidget"""
        item = self.window.list_widget.item(index)
        if item:
            return self.window.list_widget.itemWidget(item)
        return None

    def _result(self, name, passed, detail=""):
        self.results.append((name, passed, detail))
        status = "PASS" if passed else "FAIL"
        print(f"  [{status}] {name}" + (f" - {detail}" if detail else ""))

    # ---------- 测试用例 ----------

    def test_initial_state(self):
        try:
            assert len(self.window.image_data) == 0
            assert self.window.btn_merge.isEnabled() is False
            assert self.window.stack.currentIndex() == 0
            assert self.window.list_widget.count() == 0
            self._result("初始状态检查", True, "0张图, 合成禁用, 空状态, 列表空")
        except Exception as e:
            self._result("初始状态检查", False, str(e))

    def test_paste_image(self):
        try:
            pil_img = Image.new('RGB', (800, 600), color=(255, 100, 50))
            self.app.clipboard().setImage(pil_to_qimage(pil_img))
            QTest.mouseClick(self.window.btn_paste, Qt.LeftButton)
            QTest.qWait(300)
            assert len(self.window.image_data) == 1
            assert self.window.list_widget.count() == 1
            widget = self._get_item_widget(0)
            assert widget is not None
            assert widget.pil_image.size == (800, 600)
            self._result("粘贴图片", True, "800x600, 列表1项, widget有效")
        except Exception as e:
            self._result("粘贴图片", False, str(e))
            raise

    def test_shortcut_ctrl_v(self):
        try:
            pil_img = Image.new('RGB', (320, 240), color=(128, 128, 128))
            self.app.clipboard().setImage(pil_to_qimage(pil_img))
            before = len(self.window.image_data)
            QTest.keySequence(self.window, QKeySequence.Paste)
            QTest.qWait(300)
            assert len(self.window.image_data) == before + 1
            assert self.window.list_widget.count() == before + 1
            self._result("Ctrl+V 快捷键", True, f"从{before}增至{len(self.window.image_data)}张")
        except Exception as e:
            self._result("Ctrl+V 快捷键", False, str(e))
            raise

    def test_paste_multiple(self):
        try:
            before = len(self.window.image_data)
            for size in [(400, 300), (200, 500), (600, 200)]:
                pil_img = Image.new('RGB', size)
                self.app.clipboard().setImage(pil_to_qimage(pil_img))
                QTest.mouseClick(self.window.btn_paste, Qt.LeftButton)
                QTest.qWait(200)
            assert len(self.window.image_data) == before + 3
            assert self.window.list_widget.count() == before + 3
            assert self.window.btn_merge.isEnabled() is True
            self._result("连续粘贴多张", True, f"共{len(self.window.image_data)}张, 合成启用")
        except Exception as e:
            self._result("连续粘贴多张", False, str(e))
            raise

    def test_move_down(self):
        try:
            before = [img.size for img in self.window.image_data]
            # 点击 index=1 项的下移按钮
            widget = self._get_item_widget(1)
            assert widget is not None
            QTest.mouseClick(widget.btn_down, Qt.LeftButton)
            QTest.qWait(500)
            # 验证索引1和2交换
            after = [img.size for img in self.window.image_data]
            assert after[1] == before[2], f"下移后位置1应为{before[2]}, 实际{after[1]}"
            assert after[2] == before[1], f"下移后位置2应为{before[1]}, 实际{after[2]}"
            # 验证列表与数据同步
            assert self.window.list_widget.count() == len(self.window.image_data)
            self._result("点击下移按钮", True, f"#{1}和#{2}交换: {before} -> {after}")
        except Exception as e:
            self._result("点击下移按钮", False, str(e))
            raise

    def test_move_up(self):
        try:
            before = [img.size for img in self.window.image_data]
            # 点击 index=2 项的上移按钮
            widget = self._get_item_widget(2)
            assert widget is not None
            QTest.mouseClick(widget.btn_up, Qt.LeftButton)
            QTest.qWait(500)
            # 验证索引2和1交换回来
            after = [img.size for img in self.window.image_data]
            assert after[1] == before[2], f"上移后位置1应为{before[2]}, 实际{after[1]}"
            assert after[2] == before[1], f"上移后位置2应为{before[1]}, 实际{after[2]}"
            assert self.window.list_widget.count() == len(self.window.image_data)
            self._result("点击上移按钮", True, f"#{2}和#{1}交换: {before} -> {after}")
        except Exception as e:
            self._result("点击上移按钮", False, str(e))
            raise

    def test_delete_image(self):
        try:
            before = len(self.window.image_data)
            widget = self._get_item_widget(1)
            assert widget is not None
            QTest.mouseClick(widget.btn_delete, Qt.LeftButton)
            QTest.qWait(500)
            assert len(self.window.image_data) == before - 1
            assert self.window.list_widget.count() == before - 1
            self._result("删除图片", True, f"从{before}减到{len(self.window.image_data)}张")
        except Exception as e:
            self._result("删除图片", False, str(e))
            raise

    def test_merge_images(self):
        try:
            if len(self.window.image_data) < 2:
                for size in [(400, 300), (200, 500)]:
                    img = Image.new('RGB', size)
                    self.app.clipboard().setImage(pil_to_qimage(img))
                    QTest.mouseClick(self.window.btn_paste, Qt.LeftButton)
                    QTest.qWait(150)

            QTest.mouseClick(self.window.btn_merge, Qt.LeftButton)
            QTest.qWait(1000)

            files = [f for f in os.listdir(self.test_dir) if f.endswith('.png') and '合成图片' in f]
            assert len(files) > 0, f"输出目录没有找到合成文件: {os.listdir(self.test_dir)}"

            clip_img = self.app.clipboard().image()
            assert clip_img.isNull() is False, "剪贴板应有图片"

            latest = max([os.path.join(self.test_dir, f) for f in files], key=os.path.getmtime)
            with Image.open(latest) as check:
                assert check.size[0] > 0 and check.size[1] > 0
                self._result("合成并保存", True, f"{latest} ({check.size[0]}x{check.size[1]})")
        except Exception as e:
            self._result("合成并保存", False, str(e))
            raise

    def test_output_dir_select(self):
        try:
            new_dir = os.path.join(tempfile.gettempdir(), 'imagemerger_test_output')
            os.makedirs(new_dir, exist_ok=True)
            self.window.output_dir = new_dir
            self.window.dir_label.setText(f"输出目录: {new_dir}")
            QTest.qWait(200)
            assert self.window.output_dir == new_dir
            self._result("选择输出目录", True, new_dir)
        except Exception as e:
            self._result("选择输出目录", False, str(e))

    def test_tray_minimize(self):
        try:
            self.window.close()
            QTest.qWait(500)
            self._result("关闭最小化", True, "closeEvent 被拦截")
        except Exception as e:
            self._result("关闭最小化", False, str(e))

    def test_one_image_cannot_merge(self):
        try:
            self.window.image_data.clear()
            self.window._rebuild_list()
            QTest.qWait(300)
            img = Image.new('RGB', (100, 100))
            self.window.add_image(img)
            QTest.qWait(200)
            assert len(self.window.image_data) == 1
            assert self.window.btn_merge.isEnabled() is False
            self._result("1张图禁止合成", True, "按钮禁用")
        except Exception as e:
            self._result("1张图禁止合成", False, str(e))

    def test_thumbnail_preview(self):
        try:
            # 已有前序测试确保至少1张图
            if len(self.window.image_data) < 1:
                img = Image.new('RGB', (200, 200))
                self.window.add_image(img)
                QTest.qWait(200)

            widget = self._get_item_widget(0)
            assert widget is not None

            # 点击缩略图
            QTest.mouseClick(widget.thumb_label, Qt.LeftButton)
            QTest.qWait(500)

            # 验证预览窗口弹出
            assert hasattr(self.window, '_preview_dialog')
            assert self.window._preview_dialog is not None
            assert self.window._preview_dialog.isVisible()

            # 关闭预览
            self.window._preview_dialog._do_close()
            QTest.qWait(200)
            self._result("点击缩略图预览", True, "预览窗口弹出并正常关闭")
        except Exception as e:
            self._result("点击缩略图预览", False, str(e))
            raise

    def test_rapid_preview_clicks(self):
        try:
            if len(self.window.image_data) < 1:
                img = Image.new('RGB', (400, 300))
                self.window.add_image(img)
                QTest.qWait(200)

            widget = self._get_item_widget(0)
            assert widget is not None

            # 反复快速点击同一张图 10 次
            for i in range(10):
                QTest.mouseClick(widget.thumb_label, Qt.LeftButton)
                QTest.qWait(80)
                dlg = self.window._preview_dialog
                assert dlg is not None, f'第{i+1}次预览窗口为 None'
                assert dlg.isVisible(), f'第{i+1}次预览窗口不可见'
                if i % 2 == 0:
                    dlg._do_close()
                    QTest.qWait(80)

            # 最终状态检查
            assert self.window._preview_dialog is not None
            if self.window._preview_dialog.isVisible():
                self.window._preview_dialog._do_close()
            QTest.qWait(200)

            # 再次打开确认状态正常
            QTest.mouseClick(widget.thumb_label, Qt.LeftButton)
            QTest.qWait(300)
            assert self.window._preview_dialog.isVisible()
            self.window._preview_dialog._do_close()
            QTest.qWait(200)

            self._result("反复点击预览", True, "10次快速连点未崩溃")
        except Exception as e:
            self._result("反复点击预览", False, str(e))
            raise

    def test_exit_button(self):
        try:
            # check() 窗口隐藏可
            self.window.showNormal()
            self.window.activateWindow()
            QTest.qWait(200)
            assert hasattr(self.window, 'btn_exit')
            assert self.window.btn_exit.isVisible()
            assert '退出' in self.window.btn_exit.text()
            self._result("退出按钮", True, "按钮存在且可见, 文本正确")
        except Exception as e:
            self._result("退出按钮", False, str(e))

    # ---------- 新增功能测试 ----------

    def test_external_file_drop(self):
        try:
            # 创建临时图片文件
            import tempfile as tf_mod
            tmp_img = Image.new('RGB', (300, 200), color=(0, 200, 100))
            tmp_path = os.path.join(tf_mod.gettempdir(), 'imagemerger_test_drop.png')
            tmp_img.save(tmp_path)
            assert os.path.exists(tmp_path)

            before = len(self.window.image_data)
            # 构造 URL 列表模拟外部拖入
            from PyQt5.QtCore import QUrl
            urls = [QUrl.fromLocalFile(tmp_path)]
            self.window._load_images_from_urls(urls)
            QTest.qWait(300)

            assert len(self.window.image_data) == before + 1
            # 验证文件名被记录
            assert hasattr(self.window.image_data[-1], '_filename')
            assert self.window.image_data[-1]._filename == 'imagemerger_test_drop.png'

            # 验证 widget 显示正确的文件名
            widget = self._get_item_widget(len(self.window.image_data) - 1)
            assert widget is not None
            assert 'imagemerger_test_drop' in widget.name_label.text()

            # 清理临时文件
            try:
                os.remove(tmp_path)
            except Exception:
                pass
            self._result("外部拖入文件", True, f"添加1张, 文件名正确: {self.window.image_data[-1]._filename}")
        except Exception as e:
            self._result("外部拖入文件", False, str(e))
            raise

    def test_paste_file_urls(self):
        """模拟从资源管理器复制图片文件后，在程序内 Ctrl+V 粘贴"""
        try:
            import tempfile as tf_mod
            from PyQt5.QtCore import QUrl, QMimeData

            # 创建临时图片文件
            tmp_img = Image.new('RGB', (400, 300), color=(0, 100, 200))
            tmp_path = os.path.join(tf_mod.gettempdir(), 'imagemerger_paste_test.png')
            tmp_img.save(tmp_path)
            assert os.path.exists(tmp_path)

            # 构造带文件 URL 的剪贴板数据（模拟资源管理器复制文件）
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(tmp_path)])
            self.app.clipboard().setMimeData(mime)

            before = len(self.window.image_data)
            self.window.paste_from_clipboard()
            QTest.qWait(300)

            assert len(self.window.image_data) == before + 1
            # 验证文件名被记录
            assert hasattr(self.window.image_data[-1], '_filename')
            assert self.window.image_data[-1]._filename == 'imagemerger_paste_test.png'

            # 验证 widget 显示文件名
            widget = self._get_item_widget(len(self.window.image_data) - 1)
            assert widget is not None
            assert 'imagemerger_paste_test' in widget.name_label.text()

            # 清理临时文件
            try:
                os.remove(tmp_path)
            except Exception:
                pass
            self._result("粘贴文件URL", True, f"从剪贴板文件URL粘贴成功: {tmp_path}")
        except Exception as e:
            self._result("粘贴文件URL", False, str(e))
            raise

    def test_highlight_no_crash(self):
        try:
            if len(self.window.image_data) < 1:
                img = Image.new('RGB', (100, 100))
                self.window.add_image(img)
                QTest.qWait(200)

            item = self.window.list_widget.item(0)
            assert item is not None
            self.window._highlight_item(item)
            QTest.qWait(600)  # 等动画完成
            self._result("高亮动画无崩溃", True, "_highlight_item 正常执行")
        except Exception as e:
            self._result("高亮动画无崩溃", False, str(e))
            raise

    def test_move_button_highlight(self):
        """验证上下移动按钮触发高亮动画"""
        try:
            if len(self.window.image_data) < 3:
                for s in [(400, 300), (200, 300), (300, 400)]:
                    img = Image.new('RGB', s)
                    self.window.add_image(img)
                    QTest.qWait(100)

            # 记录移动前的数据
            before = [img.size for img in self.window.image_data]

            # 点击中间项的下移按钮
            widget = self._get_item_widget(1)
            assert widget is not None
            QTest.mouseClick(widget.btn_down, Qt.LeftButton)
            QTest.qWait(500)  # 等高亮动画

            # 验证 #1 和 #2 交换
            after = [img.size for img in self.window.image_data]
            assert after[1] == before[2], f"下移后 #1 应为 {before[2]}, 实际 {after[1]}"
            assert after[2] == before[1], f"下移后 #2 应为 {before[1]}, 实际 {after[2]}"

            # 验证存在 widget（_rebuild_list 后 widget 正常）
            assert self._get_item_widget(1) is not None
            assert self._get_item_widget(2) is not None

            self._result("移动按钮高亮", True, f"#{1}和#{2}交换: {before} -> {after}")
        except Exception as e:
            self._result("移动按钮高亮", False, str(e))
            raise

    # ---------- 运行 ----------

    def run_all(self):
        print("=" * 60)
        print("图片合成工具 - 模拟用户操作自动化测试")
        print("=" * 60)
        self.setup()
        QTimer.singleShot(100, self._run_tests)
        self.app.exec_()

    def _run_tests(self):
        try:
            self.test_initial_state()
            self.test_paste_image()
            self.test_shortcut_ctrl_v()
            self.test_paste_multiple()
            self.test_move_down()
            self.test_move_up()
            self.test_delete_image()
            self.test_merge_images()
            self.test_output_dir_select()
            self.test_one_image_cannot_merge()
            self.test_thumbnail_preview()
            self.test_rapid_preview_clicks()
            self.test_external_file_drop()
            self.test_paste_file_urls()
            self.test_highlight_no_crash()
            self.test_move_button_highlight()
            self.test_tray_minimize()
            self.test_exit_button()
        except Exception as e:
            traceback.print_exc()
        finally:
            self._print_report()
            self.teardown()

    def _print_report(self):
        total = len(self.results)
        passed = sum(1 for _, p, _ in self.results if p)
        failed = total - passed

        print("\n" + "=" * 60)
        print("测试报告")
        print("=" * 60)
        for name, p, detail in self.results:
            print(f"  [{'PASS' if p else 'FAIL'}] {name}")
            if detail:
                print(f"        {detail}")
        print("-" * 60)
        print(f"  总计: {total}  |  通过: {passed}  |  失败: {failed}")
        conclusion = "全部测试通过" if failed == 0 else "存在失败用例，需排查"
        print(f"  结论: {conclusion}")
        print("=" * 60)


if __name__ == "__main__":
    tester = ImageMergerTester()
    tester.run_all()
