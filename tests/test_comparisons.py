"""Regression tests for the built-in commands without an editor session."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


sublime = Mock()
sublime.platform.return_value = 'osx'
spec = importlib.util.spec_from_file_location('file_diffs', Path(__file__).resolve().parents[1] / 'file_diffs.py')
plugin = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, sublime=sublime, sublime_plugin=Mock(TextCommand=object, EventListener=object)):
    spec.loader.exec_module(plugin)


class ComparisonTests(unittest.TestCase):
    def test_selection_after_insertion_above_repeated_lines(self):
        saved = 'foo\n' * 500
        self.assertEqual(plugin.saved_selection_text(saved, 'NEW\n' + saved, [(4, 7)]), 'foo')

    def test_previous_applies_reversed_external_edits_to_original_selection(self):
        previous, current = Mock(), Mock()
        original_range = Mock()
        original_range.empty.return_value = False
        previous.sel.return_value = [original_range]
        current.sel.return_value = [original_range]
        for view, name, content in ((previous, 'left', 'old'), (current, 'right', 'new')):
            view.file_name.return_value = name
            view.substr.return_value = content
            view.change_count.return_value = 10
            view.line_endings.return_value = 'Unix'
            view.is_loading.return_value = False

        def edit_files(args):
            first, second = map(Path, args[1:])
            self.assertEqual((first.read_text(), second.read_text()), ('new', 'old'))
            second.write_text('edited old')
            previous.sel.return_value = []
            current.change_count.return_value = 11

        settings = {'apply_tempfile_changes_after_diff_tool': True}
        command = plugin.FileDiffPreviousCommand()
        command.view = current
        sublime.load_settings.return_value = settings
        sublime.ok_cancel_dialog.return_value = True
        sublime.set_timeout_async.side_effect = lambda cleanup, delay: cleanup()
        with tempfile.TemporaryDirectory() as directory:
            sublime.packages_path.return_value = directory
            with patch.object(plugin, 'previous_tab', return_value=previous), patch.object(plugin, 'record_current_view'):
                with patch.object(plugin.subprocess, 'Popen', side_effect=edit_files) as launch:
                    command.run(None, cmd=['example-diff', '$file1', '$file2'], reverse=True)
                    launch.assert_called_once()
        current.show_popup.assert_not_called()
        previous.run_command.assert_called_once_with('file_diff_replace', {
            'start': original_range.begin(), 'end': original_range.end(), 'content': 'edited old',
        })
        current.run_command.assert_not_called()

    def test_clipboard_changed_while_external_tool_was_open(self):
        command = plugin.FileDiffClipboardCommand()
        command.view = Mock()
        region = Mock()
        region.empty.return_value = False
        command.view.sel.return_value = [region]
        command.view.file_name.return_value = 'example.txt'
        command.view.change_count.return_value = 10
        command.view.substr.return_value = 'selected'
        command.view.line_endings.return_value = 'Unix'
        settings = {'apply_tempfile_changes_after_diff_tool': True, 'reverse_clipboard': True}
        sublime.load_settings.return_value = settings
        sublime.get_clipboard.side_effect = ['copied', 'copied later']
        sublime.ok_cancel_dialog.return_value = True
        sublime.set_timeout_async.side_effect = lambda cleanup, delay: cleanup()
        sublime.set_clipboard.reset_mock()

        def edit_files(args):
            selection, clipboard = map(Path, args[1:])
            self.assertEqual((selection.read_text(), clipboard.read_text()), ('selected', 'copied'))
            selection.write_text('replacement')
            command.view.sel.return_value = []

        with tempfile.TemporaryDirectory() as directory:
            sublime.packages_path.return_value = directory
            with patch.object(plugin.subprocess, 'Popen', side_effect=edit_files):
                command.run(None, cmd=['example-diff', '$file1', '$file2'])
        command.view.show_popup.assert_not_called()
        command.view.run_command.assert_called_once_with('file_diff_replace', {
            'start': region.begin(), 'end': region.end(), 'content': 'replacement',
        })
        sublime.set_clipboard.assert_not_called()

    def test_legacy_picker_with_saved_and_untitled_tabs(self):
        source, saved, untitled = Mock(), Mock(), Mock()
        for index, view in enumerate((source, saved, untitled)):
            view.id.return_value = index
            view.name.return_value = ''
            view.is_loading.return_value = False
        saved.file_name.return_value = '/example/config.pl'
        untitled.file_name.return_value = None
        untitled.size.return_value = 10
        untitled.substr.return_value = 'one\n\ntwo'
        source.sel.return_value = []
        window = source.window.return_value
        window.views.return_value = [source, saved, untitled]
        command = plugin.FileDiffTabCommand()
        command.view = source
        api = Mock(spec=['version', 'load_settings', 'set_timeout', 'Region', 'platform'])
        api.platform.return_value = 'osx'
        api.version.return_value = '4060'
        api.set_timeout.side_effect = lambda draw, delay: draw()
        with patch.object(plugin, 'sublime', api):
            for count in (0, 1, 2):
                api.load_settings.return_value = {'open_tab_preview_lines': count}
                command.run(None)
                rows = window.show_quick_panel.call_args[0][0]
                self.assertEqual(len(rows[0]), len(rows[1]))
                self.assertEqual([s for s in rows[1][1:] if s], ['one', 'two'][:count])


if __name__ == '__main__':
    unittest.main()
