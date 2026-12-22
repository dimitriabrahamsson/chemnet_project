"""Shared look for the pyvis "detailed graph" pages.

Each graph builder adds its nodes and edges, then calls ``style_network``
just before writing the HTML. Node size and distance from the center
follow study counts, labels sit outside the dots at full length, and edges
are thin and tinted with the color of the node they lead to.
"""
import math
import re

CENTER_COLOR = '#14213D'
LABEL_COLOR = '#3A4458'
FONT_FACE = 'Inter, Helvetica, Arial, sans-serif'
# Non-funder nodes (chemicals, countries, affiliations) stay neutral slate so
# the funder colours keep their meaning.
NAMED_COLORS = {'lightgreen': '#5E6B7D', 'lightblue': '#8FA3B8', 'red': '#14213D'}
_TRAILING_NUMBER = re.compile(r'(\d+)\s*$')


def edge_weight(edge):
    """Study count of an edge: the number its tooltip ends with, else its width."""
    match = _TRAILING_NUMBER.search(str(edge.get('title') or ''))
    if match:
        return int(match.group(1))
    try:
        return max(1, int(edge.get('width') or 1))
    except (TypeError, ValueError):
        return 1


def _base_color(color):
    if isinstance(color, dict):
        color = color.get('background') or color.get('border')
    color = str(color or '#9CA3AF').strip()
    return NAMED_COLORS.get(color.lower(), color)


def style_network(net, center_id):
    """Restyle a pyvis Network in place (see module docstring)."""
    weights = {}
    for edge in net.edges:
        w = edge_weight(edge)
        for end in (edge['from'], edge['to']):
            if end != center_id:
                weights[end] = max(weights.get(end, 0), w)
    top = max(weights.values(), default=1) or 1

    def share(node_id):
        return math.sqrt(max(weights.get(node_id, 1), 1) / top)

    colors = {}
    for node in net.nodes:
        base = _base_color(node.get('color'))
        colors[node['id']] = base
        node['shape'] = 'dot'
        node['borderWidth'] = 1.5
        node['font'] = {
            'size': 14, 'face': FONT_FACE, 'color': LABEL_COLOR,
            'strokeWidth': 4, 'strokeColor': '#ffffff',
        }
        node['widthConstraint'] = {'maximum': 220}
        if node['id'] == center_id:
            node['size'] = 30
            node['mass'] = 4
            node['color'] = {'background': CENTER_COLOR, 'border': CENTER_COLOR,
                             'highlight': {'background': CENTER_COLOR, 'border': CENTER_COLOR}}
            node['font'] = dict(node['font'], size=20, color=CENTER_COLOR, bold=True)
            node['widthConstraint'] = {'maximum': 320}
        else:
            node['size'] = round(7 + 21 * share(node['id']), 1)
            node['color'] = {'background': base, 'border': '#ffffff',
                             'highlight': {'background': base, 'border': CENTER_COLOR},
                             'hover': {'background': base, 'border': CENTER_COLOR}}

    for edge in net.edges:
        outer = edge['to'] if edge['from'] == center_id else edge['from']
        s = share(outer)
        edge['width'] = round(0.8 + 4 * s, 2)
        edge['color'] = {'color': colors.get(outer, '#9CA3AF'), 'opacity': 0.45,
                         'highlight': CENTER_COLOR, 'hover': CENTER_COLOR}
        edge['length'] = round(170 + 330 * (1 - s))
        edge.pop('arrows', None)

    net.force_atlas_2based(gravity=-110, central_gravity=0.01, spring_length=200,
                           spring_strength=0.06, damping=0.4, overlap=1)
    net.options.physics.stabilization = {'enabled': True, 'iterations': 400, 'fit': True}
    net.options.edges.smooth = False
    return net
