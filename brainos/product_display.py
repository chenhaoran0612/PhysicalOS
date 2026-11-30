"""What the pages are sent names every brand and model in full (issue #98).

The owner's rule: brands and models are unified, no short spellings (no ``zs``), always the full name. Robots
are saved by the full names since this issue (``robot_model.full``), but an application, a skill, a saved
device manifest or a record of a run keeps the spelling it was made with: an application's and a skill's
digest covers it, and a manifest is what the device said. So the spelling is put right where everything
passes on its way to a page: :func:`shown` is applied to every JSON answer of the backend
(``server.Handler.respond``).

It replaces ``vendor`` and ``model`` in every object that has both as text and whose brand is a listed one in
any spelling (``neuxmind_spec.product_names``). Nothing is changed in what is stored, and what is given
in is never altered: changed objects are copies. An object whose brand is not listed, or that has no such pair, comes back
as it is, so an answer without any is the same object.

Answers that are large and hold no brand or model are left alone (:data:`SKIPPED`): walking them would only
cost time.
"""
from . import sim_profiles

# Routes (the path after /api/) whose answers are not walked: long tables of numbers about one robot whose brand
# and model are not in them (the duck kit's training curves and evidence, the files of a training run).
SKIPPED = ('duck/training', 'duck/evidence', 'model-hub/rounds/history/training')
MAX_DEPTH = 40


def skipped(path):
    """Whether the answer of the request path ``path`` is left as it is."""
    route = str(path or '').split('?', 1)[0]
    route = route[5:] if route.startswith('/api/') else route.lstrip('/')
    return any(route == name or route.startswith(name + '/') for name in SKIPPED)


# Objects that have a ``vendor`` and a ``model`` and are not a robot's brand and model, by the key they are
# under: a computer as a hardware scan read it (DMI vendor, device-tree model). They are left as read.
NOT_PRODUCTS = ('system',)


def shown(value, _depth=0, _under=None):
    """``value`` with every brand and model by its full name; the same object when nothing changes."""
    if _depth > MAX_DEPTH:
        return value
    if isinstance(value, dict):
        out = None
        for key, item in value.items():
            new = shown(item, _depth + 1, key) if isinstance(item, (dict, list)) else item
            if new is not item:
                if out is None:
                    out = dict(value)
                out[key] = new
        vendor, model = value.get('vendor'), value.get('model')
        if isinstance(vendor, str) and isinstance(model, str) and vendor and _under not in NOT_PRODUCTS:
            full = sim_profiles.canonical(vendor, model)
            if full != (vendor, model):
                if out is None:
                    out = dict(value)
                out['vendor'], out['model'] = full
        return value if out is None else out
    if isinstance(value, list):
        out = None
        for index, item in enumerate(value):
            if isinstance(item, (dict, list)):
                new = shown(item, _depth + 1, _under)
                if new is not item:
                    if out is None:
                        out = list(value)
                    out[index] = new
        return value if out is None else out
    return value
