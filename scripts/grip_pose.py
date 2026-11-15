"""Fixed arm-wrestling palm grip in the game's shared neutral frame (metres)."""
import numpy as np

GRIP_STYLE = 'palm-wrap-v3'
WRIST_FRACTION = .76


def unit(vector):
    length = np.linalg.norm(vector)
    if length < 1e-10:
        raise ValueError('Degenerate grip direction.')
    return vector / length


def hand_frame(side):
    elbow = np.array([-.32 if side == 0 else .32, 1.03, 0.])
    grip = np.array([0., 1.50, 0.])
    wrist = elbow + WRIST_FRACTION * (grip-elbow)
    up = unit(grip-wrist)
    toward = np.array([1. if side == 0 else -1., 0., 0.])
    normal = unit(toward-up*np.dot(toward, up))
    return wrist, np.column_stack([np.cross(up, normal), up, normal])


def other_to_local(side, point):
    wrist, basis = palm_frame(side)
    other_wrist, other_basis = palm_frame(1-side)
    return basis.T @ (other_wrist + other_basis @ point - wrist)


def palm_frame(side):
    """Opposed palms with vertical knuckles; the wrist frame remains on the forearm."""
    wrist, _ = hand_frame(side)
    normal = np.array([1. if side == 0 else -1., 0., 0.])
    up = np.array([0., 1., 0.])
    origin = wrist.copy()
    origin[0] = -.022 if side == 0 else .022
    return origin, np.column_stack([np.cross(up, normal), up, normal])


def palm_to_hand(points, side, transition=False):
    wrist, basis = hand_frame(side)
    origin, palm_basis = palm_frame(side)
    result = (points @ palm_basis.T + origin-wrist) @ basis
    if transition:
        amount = np.clip((points[:,1]-.006)/.049, 0., 1.)
        amount = amount*amount*(3-2*amount)
        result = points+(result-points)*amount[:,None]
    return result


def skin_weights(vertices, chains):
    """Continuous ownership at finger webs; keep distant palm vertices on the palm."""
    distances = []
    for chain in chains.values():
        for start, end in zip(chain[:-1], chain[1:]):
            axis = end-start
            along = np.clip((vertices-start)@axis / np.dot(axis,axis), 0., 1.)
            distances.append(np.linalg.norm(vertices-start-along[:,None]*axis,axis=1))
    distances = np.stack(distances,axis=1).reshape(len(vertices),5,3)
    nearest = distances.min(axis=2)
    ownership = np.exp(-(nearest-nearest.min(axis=1)[:,None])/.004)
    ownership /= ownership.sum(axis=1)[:,None]
    weights = np.zeros((len(vertices),16))
    for i, chain in enumerate(chains.values()):
        local = np.exp(-(distances[:,i]-nearest[:,i,None])/.006)
        local /= local.sum(axis=1)[:,None]
        along = (vertices-chain[0]) @ unit(chain[1]-chain[0])
        blend = np.clip((along+.004)/.032,0.,1.)
        blend = blend*blend*(3-2*blend)
        gate = np.clip((.034-nearest[:,i])/.014,0.,1.)
        gate = gate*gate*(3-2*gate)
        weights[:,1+i*3:4+i*3] = local*(ownership[:,i]*blend*gate)[:,None]
    weights[:,0] = 1-weights[:,1:].sum(axis=1)
    return weights


def two_bone(root, end, first, second, bend):
    """Choose the anatomical bend branch without stretching either phalanx."""
    delta = end-root
    axis = unit(delta)
    length = np.clip(np.linalg.norm(delta), abs(first-second)+1e-6, first+second-1e-6)
    end = root+axis*length
    along = (first*first-second*second+length*length)/(2*length)
    height = np.sqrt(max(0., first*first-along*along))
    pole = bend-axis*np.dot(bend, axis)
    if np.linalg.norm(pole) < 1e-8:
        fallback = np.eye(3)[np.argmin(abs(axis))]
        pole = fallback-axis*np.dot(fallback, axis)
    pole = unit(pole)
    return root+axis*along+pole*height, end


def grip_chains(source, side):
    targets, contacts = {}, {}
    wrist, basis = palm_frame(side)
    other_wrist, other_basis = palm_frame(1-side)
    for name, chain in source.items():
        lengths = np.linalg.norm(np.diff(chain, axis=0), axis=1)
        root = chain[0].copy()
        if name == 'thumb':
            # Lock over the other index web; the thumb pad rests on skin, not on a thumb tip.
            guide = source['index'][0] + np.array([0., -.010, -.010])
            tip = other_to_local(side, guide)
            distal = unit(np.array([-1., -.30, -.20]))
            bend = np.array([.55, .70, .45])
        else:
            # Four parallel rows wrap the back of the opposing palm, never its finger gaps.
            opponent_root = other_basis.T @ (wrist+basis@root-other_wrist)
            guide = np.array([opponent_root[0], np.clip(opponent_root[1]-.05, .085, .14), -.030])
            tip = other_to_local(side, guide)
            tip[0] = root[0]
            distal = unit(-basis.T @ other_basis[:,1])
            distal[0] = 0.
            distal = unit(distal)
            bend = np.array([0., 1., 0.])
        joint_end = tip-distal*lengths[2]
        middle, joint_end = two_bone(root, joint_end, lengths[0], lengths[1], bend)
        actual_tip = joint_end+distal*lengths[2]
        targets[name] = np.array([root, middle, joint_end, actual_tip])
        contacts[name] = {'guide': tip.tolist(), 'error_m': float(np.linalg.norm(actual_tip-tip))}
    return targets, contacts
