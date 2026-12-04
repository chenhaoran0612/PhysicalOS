"""Issue #104: an application has an introduction, shown on its card instead of the steps of its workflow.

Rules under test (brainos/app_intro.py):

* the introduction is kept per application, under the id of its first version, apart from the application's
  record: saving or changing it leaves the record and its digest as they were;
* it can be given when the application is created, and changed or removed later;
* a text that is too long is refused before anything is saved.
"""
import unittest

from brainos import app_intro, revisions
from test_model_skills import Case


class Intro(Case):
    def make(self, **more):
        robot = self.connected()
        skill = self.skill(vendor='Acme', model='X1')
        return self.app.model_skills.create({'project_id': self.pid, 'task_id': self.task_id, 'name': 'Round', 'version': '1.0',
                                             'robot_id': robot['id'], 'steps': self.steps(skill), **more}), robot, skill

    def kept(self):
        return {r['id']: r['text'] for r in self.app.snapshot()[app_intro.KIND]}

    def test_an_introduction_given_at_creation_is_kept_apart_from_the_application(self):
        application, _, _ = self.make(intro='  每天早上\n巡检一遍会议室  ')

        self.assertEqual(self.kept(), {application['id']: '每天早上 巡检一遍会议室'})
        saved = self.app.store.get('applications', application['id'])
        self.assertNotIn('intro', saved)
        self.assertEqual(saved['digest'], application['digest'])

    def test_without_one_nothing_is_kept(self):
        self.make()

        self.assertEqual(self.kept(), {})

    def test_it_is_changed_and_removed_without_touching_the_application(self):
        application, _, _ = self.make()
        before = self.app.store.get('applications', application['id'])

        answer = self.app.app_intros.set({'application_id': application['id'], 'text': '巡检并报告'})

        self.assertEqual(answer, {'application_id': application['id'], 'text': '巡检并报告'})
        self.assertEqual(self.kept(), {application['id']: '巡检并报告'})
        self.assertEqual(self.app.store.get('applications', application['id']), before)
        self.app.app_intros.set({'application_id': application['id'], 'text': '   '})
        self.assertEqual(self.kept(), {})
        self.app.app_intros.set({'application_id': application['id'], 'text': None})       # removing nothing is not an error
        self.assertEqual(self.kept(), {})

    def test_every_version_of_an_application_has_the_same_one(self):
        application, robot, skill = self.make(intro='第一版写的')
        request = {'project_id': self.pid, 'source_application_id': application['id'], 'name': 'Round', 'version': '1.1',
                   'robot_id': robot['id'], 'steps': self.steps(skill) * 2}
        newer = revisions.save(self.app, {**request, 'preview_digest': revisions.preview(self.app, request)['preview_digest']})

        self.assertEqual(self.app.app_intros.of(newer), '第一版写的')
        self.app.app_intros.set({'application_id': newer['id'], 'text': '第二版改的'})

        self.assertEqual(self.kept(), {application['id']: '第二版改的'})

    def test_a_text_that_is_too_long_or_not_text_is_refused_and_nothing_changes(self):
        application, _, _ = self.make(intro='原来的')

        for bad in ('字' * (app_intro.MAX_CHARS + 1), 7, ['x']):
            with self.assertRaises(ValueError):
                self.app.app_intros.set({'application_id': application['id'], 'text': bad})
        self.assertEqual(self.kept(), {application['id']: '原来的'})
        self.app.app_intros.set({'application_id': application['id'], 'text': '字' * app_intro.MAX_CHARS})
        with self.assertRaises(ValueError):
            self.make(intro='字' * (app_intro.MAX_CHARS + 1))
        self.assertEqual(len(self.app.store.list('applications')), 1)

    def test_an_application_that_is_gone_is_said(self):
        with self.assertRaisesRegex(ValueError, '找不到这个应用'):
            self.app.app_intros.set({'application_id': 'app-nowhere', 'text': '写给谁'})
        self.assertEqual(self.kept(), {})


if __name__ == '__main__':
    unittest.main()
