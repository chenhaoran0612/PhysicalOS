"""The WonderDuck's voice lines as one file (``brainos/duck_voice.py``): what is kept from ``narration.json``, the
stored zip the kit carries and the check made before it is sent to a real duck."""
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from brainos import duck_voice


def narration(folder, lines, rate=24000, sizes=None):
    """A training project's ``narration/``: ``narration.json`` and one PCM file per line."""
    folder.mkdir(parents=True, exist_ok=True)
    index = {}
    for skill, texts in lines.items():
        index[skill] = []
        for number, text in enumerate(texts, 1):
            name = f'{skill}_{number}.pcm'
            (folder / name).write_bytes(b'\x01\x00' * (sizes or {}).get(name, 240))
            index[skill].append({'text': text, 'file': name, 'seconds': 0.01})
    (folder / 'narration.json').write_text(json.dumps({'model': 'tts', 'voice': 'x', 'rate': rate, 'lines': index}),
                                           encoding='utf-8')
    return folder


class Packing(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='nx-duck-voice-test-'))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_the_lines_and_their_sounds_become_one_stored_file_that_reads_back(self):
        source = narration(self.dir / 'narration', {'penalty': ['看我这假动作', '点球'], 'rest': ['歇会']})

        done = duck_voice.pack(source, self.dir / 'voice.zip')

        self.assertEqual(done['skills'], 2)
        self.assertEqual(done['lines'], 3)
        lines = duck_voice.read(self.dir / 'voice.zip')
        self.assertEqual([row['text'] for row in lines['penalty']], ['看我这假动作', '点球'])
        with zipfile.ZipFile(self.dir / 'voice.zip') as archive:
            self.assertEqual({info.compress_type for info in archive.infolist()}, {zipfile.ZIP_STORED})
            self.assertEqual(archive.read('rest_1.pcm'), b'\x01\x00' * 240)

    def test_the_same_lines_always_make_the_same_file(self):
        source = narration(self.dir / 'narration', {'wave': ['你好']})

        duck_voice.pack(source, self.dir / 'a.zip')
        duck_voice.pack(source, self.dir / 'b.zip')

        self.assertEqual((self.dir / 'a.zip').read_bytes(), (self.dir / 'b.zip').read_bytes())

    def test_lines_that_cannot_be_played_as_they_are_are_refused(self):
        cases = {
            'rate': ({'wave': ['你好']}, 16000, None, '采样率'),
            'odd size': ({'wave': ['你好']}, 24000, {'wave_1.pcm': 0}, '大小不对'),
        }
        for label, (lines, rate, sizes, words) in cases.items():
            with self.subTest(label):
                source = narration(self.dir / label, lines, rate=rate, sizes=sizes)
                with self.assertRaises(ValueError) as caught:
                    duck_voice.pack(source, self.dir / 'out.zip')
                self.assertIn(words, str(caught.exception))

        missing = narration(self.dir / 'missing', {'wave': ['你好']})
        (missing / 'wave_1.pcm').unlink()
        with self.assertRaisesRegex(ValueError, '不在'):
            duck_voice.pack(missing, self.dir / 'out.zip')
        for bad in ({'lines': {'../x': []}}, {'lines': {'wave': [{'file': '../../etc/passwd'}]}}, {}):
            with self.assertRaises(ValueError):
                duck_voice.lines_of(bad)

    def test_a_file_whose_index_names_a_sound_it_does_not_hold_is_not_used(self):
        with zipfile.ZipFile(self.dir / 'voice.zip', 'w') as archive:
            archive.writestr('narration.json', json.dumps({'rate': 24000, 'lines': {'wave': [{'file': 'wave_1.pcm'}]}}))

        with self.assertRaisesRegex(ValueError, '少了 wave_1.pcm'):
            duck_voice.read(self.dir / 'voice.zip')
        (self.dir / 'junk.zip').write_bytes(b'not a zip')
        with self.assertRaisesRegex(ValueError, '读不出来'):
            duck_voice.read(self.dir / 'junk.zip')


class Kit(unittest.TestCase):
    """``scripts/duck_kit.py`` keeps the lines in the private folder and copies them into the WonderDuck kit."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('duck_kit_script', Path(__file__).parents[1] / 'scripts' / 'duck_kit.py')
        self.script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.script)
        self.dir = Path(tempfile.mkdtemp(prefix='nx-duck-voice-kit-'))
        self.addCleanup(shutil.rmtree, self.dir, True)
        (self.dir / 'private').mkdir()
        (self.dir / 'kit').mkdir()

    def test_the_lines_are_collected_once_and_go_into_the_kit_with_their_checksum(self):
        narration(self.dir / 'project' / 'narration', {'wave': ['你好', '嗨'], 'rest': ['歇会']})

        self.assertEqual(self.script.collect_wonderduck_voice(self.dir / 'project', self.dir / 'private'), 0)
        said = self.script.wonderduck_voice(self.dir / 'private', self.dir / 'kit')

        voice = self.dir / 'kit' / duck_voice.FILE
        self.assertEqual(said['lines'], 3)
        self.assertEqual(said['skills'], 2)
        self.assertEqual(said['sha256'], self.script.sha256(voice))

    def test_without_lines_or_with_lines_that_do_not_read_back_the_kit_has_none(self):
        self.assertEqual(self.script.collect_wonderduck_voice(self.dir / 'project', self.dir / 'private'), 0)
        self.assertIsNone(self.script.wonderduck_voice(self.dir / 'private', self.dir / 'kit'))
        narration(self.dir / 'project' / 'narration', {'wave': ['你好']}, rate=16000)
        self.assertEqual(self.script.collect_wonderduck_voice(self.dir / 'project', self.dir / 'private'), 1)
        (self.dir / 'private' / duck_voice.FILE).write_bytes(b'broken')
        self.assertIsNone(self.script.wonderduck_voice(self.dir / 'private', self.dir / 'kit'))
        self.assertFalse((self.dir / 'kit' / duck_voice.FILE).exists())


if __name__ == '__main__':
    unittest.main()
