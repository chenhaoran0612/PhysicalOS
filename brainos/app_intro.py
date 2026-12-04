"""What an application is for, in a sentence or two (issue #104, docs/APP_GALLERY.md).

The cards of 「机器人应用」 show this instead of the steps of the workflow. It is kept apart from the
application's own record: that record's digest covers every field and a device checks the digest of
what it is sent (brainos/task_apps.py), so a text that can be changed at any time must not be in it.

One record per application (not per version): its id is the id of the application's first version.
An application without one is shown with what its task says it is for (web/app_gallery.js).
"""
from . import robot_scope
from .service import now
from .task_apps import MISSING, root_of

KIND = 'application_intros'
MAX_CHARS = 200
TOO_LONG = f'简介最多 {MAX_CHARS} 个字'


def clean(text):
    """The text as it is kept: one paragraph, no blanks around it. ``''`` for nothing."""
    if text is None:
        return ''
    if not isinstance(text, str):
        raise ValueError('简介须为文字')
    text = ' '.join(text.split())
    if len(text) > MAX_CHARS:
        raise ValueError(TOO_LONG)
    return text


class AppIntros:
    def __init__(self, platform):
        self.platform, self.store = platform, platform.store

    def snapshot(self):
        return {KIND: self.store.list(KIND)}

    def of(self, application):
        return next((r['text'] for r in self.store.list(KIND) if r['id'] == root_of(application)), '')

    def keep(self, application, text):
        """Save ``text`` (already cleaned) for ``application``; an empty text removes what was kept."""
        root = root_of(application)
        if text:
            self.store.put(KIND, {'id': root, 'project_id': robot_scope.HOME, 'text': text, 'updated_at': now()})
        elif any(r['id'] == root for r in self.store.list(KIND)):
            self.store.delete(KIND, root)
        return text

    def set(self, p):
        """Route ``applications/intro``: ``{application_id, text}``."""
        text = clean(p.get('text'))
        with self.store.atomic():
            application = next((a for a in self.store.list('applications') if a['id'] == p.get('application_id')), None)
            if application is None:
                raise ValueError(MISSING)
            self.keep(application, text)
            self.platform.audit('application.intro_changed', {'application_id': root_of(application)}, robot_scope.HOME)
        return {'application_id': root_of(application), 'text': text}
