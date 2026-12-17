"""Build private scene overrides from the user's own packaged title, never from the repo."""
from pathlib import Path
from struct import pack, unpack_from
from romfs_image import read_index

SCENE = 'gsys/ModelSceneConfigParam/Main.gsys__ModelSceneConfigParam.bgyml'
FIELD_DOF = 'agl/DepthOfFieldParam/MainField.agl__DepthOfFieldParam.bgyml'
OUTDOOR = ('HyruleField_', 'KokiriForest_', 'KakarikoVillage_', 'LostWood_', 'ZoraRiver_',
           'ZoraDomain_', 'ZoraFountain_', 'Graveyard_', 'SacredForestMeadow_', 'DeathMountainTrail_',
           'HyruleCastle.', 'GerudoValley_')
DIST = frozenset(('Dist_LowTree', 'Dist_LowTreeShadow', 'Dist_LowTreeShootLeaf',
                  'Dist_Undergrowth0', 'Dist_Undergrowth1', 'Dist_Ornament'))


def word(b, pos):
    return unpack_from('<I', b, pos)[0]


def entries(b, offset):
    if b[:4] != b'YB\x07\x00' or b[offset] != 0xc1:
        raise ValueError('Unsupported scene map')
    table = word(b, 4)
    if b[table] != 0xc2:
        raise ValueError('Missing key table')
    for i in range(word(b, offset) >> 8):
        slot = offset + 4 + 8*i
        key = word(b, slot) & 0xffffff
        if key >= word(b, table) >> 8:
            raise ValueError('Invalid scene key')
        start = table + word(b, table + 4 + 4*key)
        yield b[start:b.index(0, start)].decode('utf8'), b[slot+3], slot+4


def extend_distances(b):
    # Scene allocation budgets and shared BYML offsets belong to the title.
    # Never synthesize missing profiles, add keys or reserialize a document.
    patch = bytearray(b)
    for profile, kind, slot in entries(b, word(b, 12)):
        if profile not in ('LodSetting', 'LodSetting_hh') or kind != 0xc1:
            continue
        for name, typ, pos in entries(b, word(b, slot)):
            if name in DIST and typ == 0xd2:
                distance = unpack_from('<f', b, pos)[0]
                if 0 < distance < 500:
                    patch[pos:pos+4] = pack('<f', distance * 1.25)
    return bytes(patch)


def generate(image, destination):
    image, destination = Path(image), Path(destination)
    index = read_index(image) if image.is_file() else None
    def load(name):
        if index is None:
            return (image/name).read_bytes()
        directory, pos, size = index[name]
        if directory or size > 65536:
            raise ValueError('Unexpected scene resource')
        with image.open('rb') as src:
            src.seek(pos)
            return src.read(size)
    def write(group, name, data):
        path = destination/group/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    # Disable only the field lens pass. Leave its allocations, UI, capture
    # and all other profiles alone. Skip unknown layouts on other revisions.
    if (FIELD_DOF in index if index is not None else (image/FIELD_DOF).is_file()):
        field = bytearray(load(FIELD_DOF))
        for key, kind, pos in entries(field, word(field, 12)):
            if key == 'Enable' and kind == 0xd0 and word(field, pos) == 1:
                field[pos:pos+4] = pack('<I', 0)
                write('focus', FIELD_DOF, field)
                break

    # Keep the UI scene and baked shadows intact. Separate variants are needed
    # because shadow and reflection fields share the same runtime document.
    scene = load(SCENE)
    slots = {key:(kind, pos) for key,kind,pos in entries(scene, word(scene,12))}
    for mask in (1, 2, 3):
        patch = bytearray(scene)
        def change(name, kind, old, new):
            t,pos = slots[name]
            if t != kind or word(scene,pos) != old:
                raise ValueError('Unexpected layout for '+name)
            patch[pos:pos+4] = pack('<I', new)
        if mask & 1:
            for axis in ('Height','Width'):
                change('DepthShadowTex'+axis,0xd1,1024,1536)
        if mask & 2:
            change('CreateReflection',0xd0,0,1)
            change('WaterUpdateNldFull',0xd0,0,1)
            change('CubeMapMaxTexWidth',0xd1,128,256)
        write('scene'+str(mask), SCENE, patch)

    prefix = 'Foliage/ResFoliageScene/'
    names = index if index is not None else (p.relative_to(image).as_posix() for p in (image/prefix).glob('*.bgyml'))
    count = 0
    for name in names:
        if not name.startswith(prefix) or not name.endswith('.game__foliage__ResFoliageScene.bgyml'):
            continue
        leaf = name[len(prefix):]
        if '/' in leaf or not leaf.startswith(OUTDOOR):
            continue
        b = load(name)
        patched = extend_distances(b)
        if patched != b:
            write('foliage', name, patched)
            count += 1
    return count
