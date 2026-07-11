from jinja2 import Template

template = Template("""
{% set ns = namespace(am=[], pm=[], other=[]) %}
{% for g in room_grids %}
    {% if g.shift == 'AM Shift' %}
        {% set ns.am = g.grid.assigned_sections %}
    {% elif g.shift == 'PM Shift' %}
        {% set ns.pm = g.grid.assigned_sections %}
    {% else %}
        {% set ns.other = g.grid.assigned_sections %}
    {% endif %}
{% endfor %}
<div>
    {% if ns.am or ns.pm %}
        {% if ns.am %}AM: {{ ns.am | map(attribute='name') | join(' • ') }}{% endif %}
        {% if ns.am and ns.pm %} | {% endif %}
        {% if ns.pm %}PM: {{ ns.pm | map(attribute='name') | join(' • ') }}{% endif %}
    {% elif ns.other %}
        {{ ns.other | map(attribute='name') | join(' • ') }}
    {% else %}
        Unassigned
    {% endif %}
</div>
""")

class MockSection:
    def __init__(self, name):
        self.name = name

room_grids = [
    {
        'shift': 'AM Shift',
        'grid': {'assigned_sections': [MockSection('J1'), MockSection('J2')]}
    }
]

print(template.render(room_grids=room_grids, namespace=__import__('jinja2').utils.Namespace))
