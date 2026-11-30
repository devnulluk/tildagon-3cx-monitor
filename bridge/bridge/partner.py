"""Durable, revisioned partner preferences; no phone actions are performed here."""
import copy
import json
import os
import re
import tempfile
from pathlib import Path

from .model import normalize_number


FIELDS = {'name', 'surname', 'dial_number', 'incoming_numbers', 'priority', 'animation',
          'matrix', 'led_mode', 'led_colour', 'led_brightness', 'ringtone', 'volume'}


def validate(value, allow_empty=False):
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError('Check the partner settings fields')
    result = copy.deepcopy(value)
    for field, maximum in (('name', 40), ('surname', 60)):
        text = result[field]
        if not isinstance(text, str) or len(text) > maximum or any(ord(c) < 32 or ord(c) == 127 for c in text) or (field == 'name' and not text.strip()):
            raise ValueError('Check the display name')
        result[field] = text.strip()
    number = result['dial_number']
    if not isinstance(number, str) or len(number) > 40:
        raise ValueError('Enter a valid speed-dial number')
    number = re.sub(r'[\s().-]', '', number)
    if not (allow_empty and number == '') and not re.fullmatch(r'\+?[0-9]{2,16}', number):
        raise ValueError('Enter a valid speed-dial number')
    result['dial_number'] = number
    numbers = result['incoming_numbers']
    if not isinstance(numbers, list) or len(numbers) > 8:
        raise ValueError('Use at most eight incoming numbers')
    cleaned = []
    for number in numbers:
        if not isinstance(number, str) or len(number) > 40 or not re.fullmatch(r'[+0-9 ().-]+', number):
            raise ValueError('Check the incoming numbers')
        number = normalize_number(number, '44')
        if not re.fullmatch(r'\+?[0-9]{7,15}', number):
            raise ValueError('Use full telephone numbers for incoming matching')
        if number not in cleaned:
            cleaned.append(number)
    result['incoming_numbers'] = cleaned
    if type(result['priority']) is not bool:
        raise ValueError('Priority must be on or off')
    for field, allowed in (('animation', ('bunny', 'hearts', 'standard')), ('matrix', ('heart', 'name', 'off')),
                           ('led_mode', ('normal', 'pulse', 'steady')), ('ringtone', ('partner', 'priority', 'direct', 'silent'))):
        if result[field] not in allowed:
            raise ValueError('Choose a supported call effect')
    if not isinstance(result['led_colour'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', result['led_colour']):
        raise ValueError('Choose a valid LED colour')
    result['led_colour'] = result['led_colour'].lower()
    for field, low, high in (('led_brightness', 0, 100), ('volume', -1, 75)):
        if type(result[field]) is not int or not low <= result[field] <= high:
            raise ValueError('Brightness or volume is outside its supported range')
    return result


class PartnerSettings:
    def __init__(self, path, config, seed=None):
        self.path = Path(path)
        target = next((t for t in config.get('speed_dials', []) if t.get('id') == 'kz'), {})
        number = target.get('number', '')
        self.original_numbers = [number] if number else []
        defaults = dict(name=config.get('contacts', {}).get(number) or config.get('partner_name') or 'Partner',
            surname=config.get('partner_surname', ''), dial_number=number, incoming_numbers=[number] if len(number) >= 7 else [],
            priority=True, animation='bunny', matrix='heart', led_mode='normal', led_colour='#ff008c',
            led_brightness=100, ringtone='partner', volume=-1)
        if seed is not None:
            if not isinstance(seed, dict) or set(seed)-FIELDS:
                raise ValueError('Invalid partner settings seed')
            defaults.update(seed)
        self.value = validate(defaults, allow_empty=True)
        self.revision = 0
        if self.path.exists():
            stored = json.loads(self.path.read_text(encoding='utf-8'))
            if set(stored) != {'revision', 'settings'} or type(stored['revision']) is not int or stored['revision'] < 1:
                raise ValueError('Invalid saved partner settings')
            self.value = validate(stored['settings'])
            self.revision = stored['revision']

    def snapshot(self):
        return dict(copy.deepcopy(self.value), revision=self.revision)

    def save(self, value):
        if not isinstance(value, dict) or set(value) != FIELDS | {'revision'} or type(value['revision']) is not int:
            raise ValueError('Check the partner settings fields')
        if value['revision'] != self.revision:
            raise ValueError('Settings changed in another tab. Reload them before saving.')
        settings = validate({k: v for k, v in value.items() if k != 'revision'})
        revision = self.revision + 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            fd, temporary = tempfile.mkstemp(prefix='.partner-', suffix='.tmp', dir=self.path.parent)
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                os.chmod(temporary, 0o600)
                json.dump({'revision': revision, 'settings': settings}, handle, ensure_ascii=False)
                handle.flush(); os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)
        self.value, self.revision = settings, revision
        return self.snapshot()

    def apply_speed_dial(self, actions):
        if actions is not None and self.value['dial_number'] and callable(getattr(actions, 'update_partner_speed_dial', None)):
            actions.update_partner_speed_dial(self.value['name'], self.value['dial_number'])

    def model_config(self, config):
        result = dict(config)
        managed = {normalize_number(n, '44') for n in self.original_numbers}
        result['priority_callers'] = [n for n in config.get('priority_callers', []) if normalize_number(n, '44') not in managed]
        if self.value['priority']:
            result['priority_callers'] += self.value['incoming_numbers']
        contacts = dict(config.get('contacts', {}))
        for number in list(contacts):
            if normalize_number(number, '44') in managed:
                del contacts[number]
        for number in self.value['incoming_numbers']:
            contacts[number] = self.value['name'] + (' '+self.value['surname'] if self.value['surname'] else '')
        result['contacts'] = contacts
        return result

    def decorate(self, state):
        if not self.value['dial_number']:
            return
        state['partner_profile'] = self.snapshot()
        targets = set(self.value['incoming_numbers'])
        for call in state.get('own', {}).get('calls', []):
            call['partner'] = bool(not call.get('peer_extension') and normalize_number(call.get('peer_number'), '44') in targets)
            if call['partner']:
                call['peer_name'] = self.value['name'] + (' '+self.value['surname'] if self.value['surname'] else '')
                call['peer_name_likely'] = False
                call['peer_name_source'] = 'partner_settings'

    def admin_snapshot(self, reports):
        value = self.snapshot()
        delivery = {}
        for device in ('spaceagon', 'waveshare'):
            report = reports.get('devices', {}).get(device, {})
            revision = report.get('settings', {}).get('partner_revision')
            delivery[device] = ('offline' if not report.get('online') else
                'update_required' if revision is None else 'applied' if revision == self.revision else 'pending')
        return {'settings': value, 'delivery': delivery}
