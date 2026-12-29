"""Temporary material channel comparisons, with the scene lights and shape intact."""
from contextlib import contextmanager


@contextmanager
def isolate(materials, mode):
    """Mute one channel on simple Principled surfaces and restore even on render errors."""
    channels = {'no_coat': ('Coat Weight',), 'no_gloss': ('Coat Weight', 'Specular IOR Level'),
                'no_bump': ('Normal', 'Coat Normal'), 'base': ()}
    if mode not in channels:
        raise ValueError(mode)
    changes = []
    try:
        for mat in dict.fromkeys(materials):
            tree = mat.node_tree
            outputs = [n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output] if tree else []
            if len(outputs) != 1 or not outputs[0].inputs['Surface'].is_linked:
                raise ValueError('Expected one connected material output')
            surface = outputs[0].inputs['Surface']
            bs = surface.links[0].from_node
            if bs.type != 'BSDF_PRINCIPLED':
                raise ValueError('Expected a single Principled surface')
            if mode == 'base':
                emit = tree.nodes.new('ShaderNodeEmission')
                changes.append((tree, surface, surface.links[0].from_socket, None, emit))
                color = bs.inputs['Base Color']
                if color.is_linked:
                    tree.links.new(color.links[0].from_socket, emit.inputs['Color'])
                else:
                    emit.inputs['Color'].default_value = color.default_value
                tree.links.new(emit.outputs[0], surface)
            else:
                for name in channels[mode]:
                    socket = bs.inputs[name]
                    saved = socket.links[0].from_socket if socket.is_linked else None
                    value = socket.default_value
                    reset = (0., 0., 0.) if socket.type == 'VECTOR' else 0.
                    changes.append((tree, socket, saved, tuple(value) if socket.type == 'VECTOR' else value, None))
                    if saved is not None:
                        tree.links.remove(socket.links[0])
                    socket.default_value = reset
        yield
    finally:
        for tree, socket, source, value, tmp in reversed(changes):
            if tmp is not None:
                tree.nodes.remove(tmp)
            else:
                socket.default_value = value
            if source is not None:
                tree.links.new(source, socket)
