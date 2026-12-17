"""Build private scene overrides from the user's own packaged title, never from the repo."""
from pathlib import Path
from struct import pack, unpack_from
from romfs_image import read_index

SCENE = 'gsys/ModelSceneConfigParam/Main.gsys__ModelSceneConfigParam.bgyml'
OUTDOOR = ('HyruleField_', 'KokiriForest_', 'KakarikoVillage_', 'LostWood_', 'ZoraRiver_',
           'ZoraDomain_', 'ZoraFountain_', 'Graveyard_', 'SacredForestMeadow_', 'DeathMountainTrail_',
           'HyruleCastle.', 'GerudoValley_')
DIST = dict(Dist_LowTree=120, Dist_LowTreeShadow=25, Dist_LowTreeShootLeaf=35,
            Dist_Undergrowth0=25, Dist_Undergrowth1=50, Dist_Ornament=90)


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


def foliage_map(b, pos, depth=0):
    if depth > 3 or word(b, 8):
        raise ValueError('Unexpected foliage schema')
    values = {}
    for name, kind, slot in entries(b, pos):
        if kind == 0xc1:
            values[name] = foliage_map(b, word(b, slot), depth+1)
        elif kind in (0xd0, 0xd1, 0xd2, 0xd3):
            values[name] = (kind, b[slot:slot+4])
        else:
            raise ValueError('Unknown foliage field')
    return values


def encode(tree):
    def keys(node):
        yield from node
        for value in node.values():
            if isinstance(value, dict):
                yield from keys(value)
    names = sorted(set(keys(tree)))
    ids = {name:i for i,name in enumerate(names)}
    data = bytearray(pack('<4I', 0x00074259, 16, 0, 0))
    data.extend(pack('<I', len(names)<<8 | 0xc2))
    offsets = bytearray()
    chars = bytearray()
    for name in names + [None]:
        offsets.extend(pack('<I', 8 + 4*len(names) + len(chars)))
        if name is not None:
            chars.extend(name.encode() + b'\0')
    data.extend(offsets + chars)
    data.extend(bytes(-len(data) % 4))

    def emit(node):
        base = len(data)
        data.extend(pack('<I', len(node)<<8 | 0xc1))
        data.extend(bytes(8*len(node)))
        for i, name in enumerate(sorted(node)):
            value = node[name]
            if isinstance(value, dict):
                kind, raw = 0xc1, pack('<I', emit(value))
            else:
                kind, raw = value
            at = base+4+8*i
            data[at:at+8] = pack('<I', kind<<24 | ids[name]) + raw
        return base
    data[12:16] = pack('<I', emit(tree))
    if foliage_map(data, word(data, 12)) != tree:
        raise ValueError('Foliage round trip failed')
    return data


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
        tree = foliage_map(b,word(b,12))
        for profile in ('LodSetting','LodSetting_hh'):
            lod = tree.setdefault(profile,{})
            for key, target in DIST.items():
                old = lod.get(key)
                if old:
                    if old[0] != 0xd2:
                        raise ValueError(key)
                    distance = unpack_from('<f', old[1])[0]
                    if not 0 < distance < 500:
                        continue
                    target = distance * 1.25
                lod[key] = (0xd2, pack('<f',target))
        write('foliage', name, encode(tree))
        count += 1
    if not count:
        raise ValueError('No outdoor foliage profiles found')
    return count
