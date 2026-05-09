#!/usr/bin/env python3
"""
migrate-v8-data.py

用途：把 V8 / 旧版番茄钟数据迁移为当前 web/pomodoro_record.json 可识别的状态文件。

支持两类输入：
1. 直接状态文件：{"tasks": [...], "groups": [...], ...}
2. 浏览器 localStorage 导出：{"pomodoro_state_xxx": "{...}", "pomo_ud_xxx": "{...}"}

默认输入：/home/yufangzheng/.openclaw/my_save/pomodoro_record.json
默认输出：当前目录的 pomodoro_record.json
"""
import argparse
import json
import os
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SOURCE = '/home/yufangzheng/.openclaw/my_save/pomodoro_record.json'
DEFAULT_OUT = os.path.join(SCRIPT_DIR, 'pomodoro_record.json')
DEFAULT_GROUP_ID = 'default'
STORAGE_SCHEMA_VERSION = 8


def create_default_group():
    return {
        'id': DEFAULT_GROUP_ID,
        'name': '默认分组',
        'createdAt': '1970-01-01T00:00:00.000Z',
        'taskIds': [],
    }


def try_parse_json(value):
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except Exception:
            return None
    return value


def is_state_payload(obj):
    return isinstance(obj, dict) and any(k in obj for k in ('tasks', 'groups', 'sessionLog', 'timer'))


def extract_state_payload(payload, preferred_user=None):
    parsed = try_parse_json(payload)
    if not isinstance(parsed, dict):
        return None
    if is_state_payload(parsed):
        return parsed

    preferred_keys = []
    if preferred_user:
        preferred_keys.extend([
            f'pomo_ud_{preferred_user}',
            f'pomodoro_state_{preferred_user}',
        ])
    preferred_keys.extend(['pomo_ud_anonymous', 'pomodoro_state_anonymous'])

    for key in preferred_keys:
        if key in parsed:
            nested = extract_state_payload(parsed[key], preferred_user)
            if nested:
                return nested

    for key, value in parsed.items():
        if not (str(key).startswith('pomo_ud_') or str(key).startswith('pomodoro_state_')):
            continue
        nested = extract_state_payload(value, preferred_user)
        if nested:
            return nested
    return None


def resolve_group_id(group_id, groups):
    group_ids = {str(g.get('id')) for g in (groups or []) if isinstance(g, dict) and g.get('id')}
    gid = str(group_id) if group_id else DEFAULT_GROUP_ID
    return gid if gid in group_ids else DEFAULT_GROUP_ID


def normalize_task(task, groups):
    now = datetime.now().isoformat()
    return {
        'id': str(task.get('id') or datetime.now().strftime('%y%m%d%H%M%S%f')),
        'name': str(task.get('name') or '(未命名任务)'),
        'done': bool(task.get('done', False)),
        'spentPomodoros': int(task.get('spentPomodoros') or 0),
        'spentMinutes': int(task.get('spentMinutes') or 0),
        'createdAt': str(task.get('createdAt') or now),
        'groupId': resolve_group_id(task.get('groupId'), groups),
    }


def normalize_timer(timer):
    timer = timer if isinstance(timer, dict) else {}
    return {
        'timerEndAt': timer.get('timerEndAt') if timer.get('timerEndAt') else None,
        'duration': int(timer.get('duration') or 25 * 60),
        'activeTaskId': str(timer.get('activeTaskId')) if timer.get('activeTaskId') else None,
    }


def sync_group_task_ids(groups, tasks):
    group_map = {g['id']: g for g in groups if isinstance(g, dict) and g.get('id')}
    for group in group_map.values():
        group['taskIds'] = []
    for task in tasks:
        gid = resolve_group_id(task.get('groupId'), groups)
        task['groupId'] = gid
        if task.get('id') and gid in group_map and task['id'] not in group_map[gid]['taskIds']:
            group_map[gid]['taskIds'].append(task['id'])


def normalize_groups(groups):
    seen = set()
    normalized = []
    for group in (groups or []):
        if not isinstance(group, dict) or not group.get('id'):
            continue
        gid = str(group['id'])
        if gid in seen:
            continue
        seen.add(gid)
        normalized.append({
            'id': gid,
            'name': str(group.get('name') or '未命名分组'),
            'createdAt': str(group.get('createdAt') or datetime.now().isoformat()),
            'taskIds': [str(tid) for tid in (group.get('taskIds') or [])],
        })
    if DEFAULT_GROUP_ID not in seen:
        normalized.insert(0, create_default_group())
    return normalized


def migrate_record(data):
    data = data if isinstance(data, dict) else {}
    groups = normalize_groups(data.get('groups') or [])
    tasks = [normalize_task(task, groups) for task in (data.get('tasks') or []) if isinstance(task, dict)]
    sync_group_task_ids(groups, tasks)
    return {
        'schemaVersion': STORAGE_SCHEMA_VERSION,
        'tasks': tasks,
        'groups': groups,
        'currentGroupId': resolve_group_id(data.get('currentGroupId'), groups),
        'sessionLog': data.get('sessionLog') if isinstance(data.get('sessionLog'), list) else [],
        'timer': normalize_timer(data.get('timer') or {}),
    }


def load_source(path, preferred_user=None):
    if not os.path.exists(path):
        return None, f'源文件不存在：{path}'
    size = os.path.getsize(path)
    if size == 0:
        return None, f'源文件为空：{path}'
    with open(path, 'r', encoding='utf-8') as fh:
        raw = fh.read()
    parsed = try_parse_json(raw)
    if parsed is None:
        return None, f'源文件不是合法 JSON：{path}'
    payload = extract_state_payload(parsed, preferred_user)
    if payload is None:
        return None, f'未在源文件中识别到 tasks/groups 或 localStorage 导出键：{path}'
    return payload, f'已识别输入：{path}'


def main():
    parser = argparse.ArgumentParser(description='Migrate V8/localStorage pomodoro data to current web state JSON')
    parser.add_argument('--input', default=os.environ.get('V8_SOURCE', DEFAULT_SOURCE), help='源 JSON 路径')
    parser.add_argument('--output', default=DEFAULT_OUT, help='输出 JSON 路径')
    parser.add_argument('--preferred-user', default=os.environ.get('V8_PREFERRED_USER', ''), help='优先匹配的用户ID')
    args = parser.parse_args()

    source_data, note = load_source(args.input, args.preferred_user or None)
    print(f'Source: {args.input}')
    print(f'Output: {args.output}')
    print(note)

    migrated = migrate_record(source_data or {})
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, 'w', encoding='utf-8') as fh:
        json.dump(migrated, fh, ensure_ascii=False, indent=2)

    print(f'Migrated: tasks={len(migrated["tasks"])}, groups={len(migrated["groups"])}')
    print('Done.')


if __name__ == '__main__':
    main()
