"""Stopping the P.E.T. (player report: it cannot be stopped while it is in action):
- while it collects out of combat, the window's button and E put it away, and Passive calls it back to the ship; the box stays;
- in combat it is not put away and the client's text says so, except in passive mode when the P.E.T. itself has neither fired nor been
  hit within out_of_combat_sec (forum 127074): a ship under steady alien fire can still put it away.

Usage: python -I test_pet_stop.py
"""
import math, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..')]
import test_pve_events as T     # noqa: E402
import pet as PETM              # noqa: E402
import world as WM              # noqa: E402

IN_COMBAT = '0|A|STM|msg_pet_in_combat'
SEC = WM.ITEMS['out_of_combat_sec']


def setup(name):
    pr = T.new_profile(name)
    m = T.shop(pr)
    m.reward('pet_pet10', 1)
    pet = m.pet
    w, _ = T.world(pr)
    pet.w = w
    w.pet = pet
    sent = []
    pet.send = w.send = lambda msgs, *a, **k: sent.extend(msgs)
    pet.gear_list = lambda: [(g, 1, True) for g in (PETM.PASSIVE, PETM.GUARD, PETM.AUTO_LOOT)]
    pet.gear_range = lambda g: 2000
    w.hero = WM.Mover(3000, 3000)
    w.boxes.clear()
    return pet, w, sent


def out(pet, w, gear):
    """In space with the gear chosen, nobody in combat."""
    if not pet.active:
        pet.request({'petRequestType': PETM.LAUNCH})
    assert pet.active
    w.last_combat = pet.last_fight = 0
    pet.gear_request({'gearTypeToActivate': {'typeValue': gear}})
    assert pet.d['gear'] == gear


def texts(sent):
    return [f['message'] for n, f in sent if n == 'LegacyModule']


def collecting():
    pet, w, sent = setup('ps_collect')
    with w.lock:
        for kind in (PETM.DEACTIVATE, PETM.TOGGLE, None):
            out(pet, w, PETM.AUTO_LOOT)
            box = w.drop_box('BONUS_BOX', 4500, 3000, {}, 60)
            now = time.time()
            pet.tick(now)
            assert pet.task == ('box', box) and pet.mover.x1 == 4500
            assert not pet.in_fight(), 'collecting is not combat'
            sent.clear()
            if kind is not None:
                pet.request({'petRequestType': kind})
                assert not pet.active and pet.task is None and IN_COMBAT not in texts(sent)
            else:
                pet.gear_request({'gearTypeToActivate': {'typeValue': PETM.PASSIVE}})
                assert pet.task is None
                pet.tick(now + 0.1)                      # the next step already turns it back to the ship
                assert math.hypot(pet.mover.x1 - 3000, pet.mover.y1 - 3000) < 400, (pet.mover.x1, pet.mover.y1)
                assert any(n == 'MoveCommand' and f['userId'] == pet.pid for n, f in sent)
                pet.tick(now + 60)
            assert box in w.boxes
            w.boxes.clear()
    w.stop()
    print('Collecting: button and E stop the P.E.T., Passive calls it back, the box stays: ok')


def combat():
    pet, w, sent = setup('ps_combat')

    def stop(kind):
        sent.clear()
        pet.request({'petRequestType': kind})
        return not pet.active

    with w.lock:
        for kind in (PETM.DEACTIVATE, PETM.TOGGLE):
            for gear in (PETM.AUTO_LOOT, PETM.GUARD):
                out(pet, w, gear)
                w.last_combat = time.time()              # the ship fights: only a passive P.E.T. may leave
                assert not stop(kind) and IN_COMBAT in texts(sent)
            pet.gear_request({'gearTypeToActivate': {'typeValue': PETM.PASSIVE}})
            pet.last_fight = time.time()                 # it fired or was hit just now
            assert not stop(kind) and IN_COMBAT in texts(sent)
            pet.last_fight = time.time() - SEC - 1
            w.last_combat = time.time()                  # the ship is still under fire
            assert stop(kind) and '0|A|STM|msg_pet_deactivated' in texts(sent) and IN_COMBAT not in texts(sent)
        out(pet, w, PETM.PASSIVE)
        w.last_combat = time.time()
        pet.owner_hit(1)                                 # the player's own laser counts as a hit too
        assert not stop(PETM.DEACTIVATE) and IN_COMBAT in texts(sent)
    w.stop()
    print('Combat: blocked with the text; a passive P.E.T. that neither fired nor was hit is put away: ok')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    collecting()
    combat()
    print('OK: stopping the P.E.T.')
    sys.stdout.flush()
    os._exit(0)
