"""Persisted-only task display: no device polling, simulation startup or cloud access.

A scene is the currently saved environment. Historical runs have no scene digest,
so their association with the task does not prove a match to that environment.
"""
from datetime import datetime, timezone

from . import robot_model, robot_scope
from .contracts import required_text

SUMMARY_FIELDS = ('id', 'operation_id', 'robot_id', 'run_id', 'kind', 'state', 'run_status',
                  'progress', 'stop_reason', 'error', 'started_at', 'ended_at', 'duration_s',
                  'distance_m', 'note', 'simulated', 'followed_at', 'samples', 'events',
                  'steps', 'steps_passed', 'project_id')
SOURCES = {'agent': '工程助手生成', 'empty': '空场地', 'stage': '自带场地'}


def _pick(value, fields):
    return {key: value[key] for key in fields if key in value}


def _product(value):
    product = (value or {}).get('product') or {}
    return _pick(product, ('vendor', 'model')) if product.get('vendor') and product.get('model') else None


def _applications(store, task_id):
    roots = [binding['application_id'] for binding in store.list('task_applications')
             if binding.get('project_id') == task_id]
    versions = store.list('applications')
    groups = [[app for app in versions if (app.get('root_application_id') or app['id']) == root]
              for root in roots]
    newest = [max(group, key=lambda app: app.get('created_at', '')) for group in groups if group]
    return newest, {app['id'] for group in groups for app in group}


def _environment(saved, product):
    if not saved:
        return None
    scene = saved.get('scene') or {}
    objects, props, places = (scene.get(key) or [] for key in ('objects', 'props', 'places'))
    model = saved.get('model') or {}
    return {
        **_pick(saved, ('scene_id', 'built_at', 'source', 'render_error')),
        'preview': saved.get('preview') is True,
        'source_name': SOURCES.get(saved.get('source'), ''),
        'summary': scene.get('summary') or '',
        'product': _product(saved),
        'model': _pick(model, ('kind', 'profile_id', 'name', 'family')),
        'notes': [note for note in saved.get('notes', []) if isinstance(note, str)],
        'places': [str(place.get('name') or '') for place in places],
        # Same description-row count as the simulation page, including floor and sky.
        'item_count': len(objects) + len(props) + len(places) + int(bool(scene)) + int(bool(scene.get('sky'))),
        'stale': bool(product) and robot_model.key(saved.get('product')) != robot_model.key(product),
    }


def _skills(store, applications, record, product):
    registered = {skill['id']: skill for skill in store.list('skills')}
    chosen = {}
    for app in applications:
        for step in app.get('steps') or []:
            skill = registered.get(step.get('skill_id'), {})
            key = step.get('entrypoint') or skill.get('entrypoint') or step.get('skill_id')
            if key:
                chosen = {**chosen, key: skill.get('name') or key}
    environments = record.get('envs') or {}
    for key in environments:
        if key not in chosen:
            chosen = {**chosen, key: key}
    return [{'id': key, 'title': title,
             'environment': _environment((environments.get(key) or {}).get('saved'), product)}
            for key, title in chosen.items()]


def _operations(store, task, record, application_ids):
    releases = {release['id']: release for release in store.list('deployments')}
    applications = {app['id']: app for app in store.list('applications')}
    chosen_robot, sim_robot = task.get('robot_id'), record.get('robot_id')
    matched = []
    for operation in store.list('operations'):
        release = releases.get(operation.get('release_id'), {})
        app_id = operation.get('application_id') or release.get('application_id')
        robot_id = operation.get('robot_id')
        belongs = app_id in application_ids or (sim_robot and robot_id == sim_robot)
        # Same fallback as task run boards: direct robot records have no application.
        if not applications.get(app_id) and chosen_robot and robot_id == chosen_robot:
            belongs = True
        if belongs:
            matched.append(operation['id'])
    return matched


def snapshot(platform, parameters):
    """Read an account-local snapshot. Access only ``platform.store`` by design."""
    task_id = required_text(parameters.get('project_id'), '任务', 200)
    store = platform.store
    task = next((item for item in robot_scope.tasks(store.list('projects')) if item['id'] == task_id), None)
    if task is None:
        raise ValueError('找不到这个任务，它可能已经被删除；请刷新页面')
    applications, application_ids = _applications(store, task_id)
    record = next((item for item in store.list('task_sims') if item.get('project_id') == task_id), {})
    robots = {robot['id']: robot for robot in store.list('robots')}
    robot = robots.get(record.get('robot_id')) or robots.get(task.get('robot_id'))
    product = _product(robots.get(task.get('robot_id'))) or next(
        (_product(app) for app in applications if _product(app)), None)
    operation_ids = _operations(store, task, record, application_ids)
    summaries = [_pick(run, SUMMARY_FIELDS) for run in store.list('run_records')
                 if run.get('operation_id') in operation_ids]
    robot_view = ({**_pick(robot, ('id', 'name')),
                   'simulated': bool(robot.get('sim') or (robot.get('manifest') or {}).get('simulated'))}
                  if robot else None)
    return {'task': _pick(task, ('id', 'name', 'objective', 'robot_id')),
            'skills': _skills(store, applications, record, product), 'robot': robot_view,
            'active_skill_id': record.get('active'), 'summaries': summaries, 'operation_ids': operation_ids,
            'updated_at': datetime.now(timezone.utc).isoformat()}
