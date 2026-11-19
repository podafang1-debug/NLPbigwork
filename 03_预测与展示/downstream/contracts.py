"""Shared query vocabulary; importing this module needs no model dependencies."""
CORE = frozenset({'CHN','USA','JPN','KOR','AUS','CAN','MEX'})
PHASES = ('new_or_upgrade','preparation','relief')
MEASURES = frozenset({'trade_restriction','tariff','financial_or_asset_freeze',
    'export_control_or_entity_list','investment','energy_or_resources',
    'shipping_or_transport','other_economic','uncertain'})
