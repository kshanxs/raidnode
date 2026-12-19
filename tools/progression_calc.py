#!/usr/bin/env python3
"""TH19 (Dec 2026) Clash of Clans progression, ore, CWL medal, and helper break-even calculator.

Pure stdlib module with a small CLI so players can substitute live patch numbers without editing
code. Example:
    python3 tools/progression_calc.py cwl --builders 6 --hammer-days 16 --event-mult 0.5 --gp-mult 0.8
    python3 tools/progression_calc.py helper --gems 500 --event-mult 1.0
    python3 tools/progression_calc.py loot --t-attack 15 --t-search 5 --league-bonus 823000 --outer-loot 600000
    python3 tools/progression_calc.py ore-ttm --shiny-cost 79760 --glowy-cost 5100 --starry-cost 705 \
        --shiny-day 2806 --glowy-day 131.22 --starry-day 9.18
"""
from __future__ import annotations

import argparse
import json

SNACK_BONUS_RATE = 0.06
GOBLIN_BUILDER_GEMS_PER_DAY = 40.0
GEM_PER_SHINY = 0.5
GEM_PER_GLOWY = 3.0
GEM_PER_STARRY = 20.0


def loot_per_hour(t_attack: float, t_search: float, league_bonus: float, outer_loot: float) -> float:
    """Combined resources per hour: (3600 / (t_attack + t_search)) * (league_bonus + outer_loot)."""
    cycle = t_attack + t_search
    if cycle <= 0:
        raise ValueError('t_attack + t_search must be > 0')
    return (3600.0 / cycle) * (league_bonus + outer_loot)


def daily_ore_income(star_bonus: float, war_ore_daily: float, snack_rate: float = SNACK_BONUS_RATE) -> float:
    """Expected daily ore: StarBonus_TH * (1 + snack_rate) + WarOre_daily."""
    if snack_rate < 0:
        raise ValueError('snack_rate must be >= 0')
    return star_bonus * (1.0 + snack_rate) + war_ore_daily


def ore_time_to_max(
    shiny_cost: float,
    glowy_cost: float,
    starry_cost: float,
    shiny_day: float,
    glowy_day: float,
    starry_day: float,
) -> dict:
    """Days to max each ore and the binding bottleneck."""
    days = {}
    for name, cost, rate in (
        ('shiny', shiny_cost, shiny_day),
        ('glowy', glowy_cost, glowy_day),
        ('starry', starry_cost, starry_day),
    ):
        if cost <= 0:
            days[name] = 0.0
        elif rate <= 0:
            days[name] = float('inf')
        else:
            days[name] = cost / rate
    bottleneck = max(days, key=lambda k: days[k])
    return {'days': days, 'bottleneck': bottleneck, 'max_days': days[bottleneck]}


def prospector_shiny_to_starry(shiny_spent: float = 2000.0, starry_gained: float = 2.0) -> dict:
    """Gem-equivalent destruction ratio for converting Shiny Ore into Starry Ore via Prospector."""
    if shiny_spent <= 0 or starry_gained <= 0:
        raise ValueError('shiny_spent and starry_gained must be > 0')
    gem_in = shiny_spent * GEM_PER_SHINY
    gem_out = starry_gained * GEM_PER_STARRY
    return {
        'gem_in': gem_in,
        'gem_out': gem_out,
        'value_retained_pct': (gem_out / gem_in) * 100.0,
        'value_destroyed_pct': (1.0 - gem_out / gem_in) * 100.0,
    }


def cwl_potion_vs_hammer(
    builders: int = 6,
    hammer_days: float = 16.0,
    event_mult: float = 1.0,
    gp_mult: float = 1.0,
) -> dict:
    """Compare 4 Builder Potions (120 CWL medals) vs. 1 Hammer of Building (120 CWL medals)."""
    if builders <= 0 or event_mult <= 0 or gp_mult <= 0 or hammer_days <= 0:
        raise ValueError('builders, hammer_days, event_mult, and gp_mult must be > 0')
    potion_hrs_per_medal = (9.0 * builders) / (30.0 * event_mult * gp_mult)
    potion_days = (potion_hrs_per_medal * 120.0) / 24.0
    hammer_hrs_per_medal = (hammer_days * 24.0) / 120.0
    advantage_pct = ((potion_hrs_per_medal - hammer_hrs_per_medal) / hammer_hrs_per_medal) * 100.0
    return {
        'potion_hrs_per_medal': round(potion_hrs_per_medal, 4),
        'potion_days_per_120_medals': round(potion_days, 2),
        'hammer_hrs_per_medal': round(hammer_hrs_per_medal, 4),
        'winner': 'builder_potions' if potion_hrs_per_medal > hammer_hrs_per_medal else 'hammer',
        'potion_advantage_pct': round(advantage_pct, 2),
    }


def helper_break_even_days(gem_cost: float, event_mult: float = 1.0) -> float:
    """Break-even days for +1 hr/day Helper Hut upgrade vs. Goblin Builder (40g/day flat)."""
    if gem_cost <= 0 or event_mult <= 0:
        raise ValueError('gem_cost and event_mult must be > 0')
    # During Hammer Jam (event_mult=0.5), Goblin Builder yields 1/0.5 = 2x normal days per gem,
    # so permanent helper break-even doubles to 1.2 * G.
    base_days = gem_cost / (GOBLIN_BUILDER_GEMS_PER_DAY / 24.0)
    return base_days / event_mult


def ranked_medals(t_offense: float, t_defense: float, t_league_max: float, m_league_max: float) -> float:
    """Ranked Medals: ((t_offense + t_defense) / t_league_max) * m_league_max."""
    if t_league_max <= 0:
        raise ValueError('t_league_max must be > 0')
    return ((t_offense + t_defense) / t_league_max) * m_league_max


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_loot = sub.add_parser('loot', help='Combined loot per hour')
    p_loot.add_argument('--t-attack', type=float, required=True)
    p_loot.add_argument('--t-search', type=float, required=True)
    p_loot.add_argument('--league-bonus', type=float, required=True)
    p_loot.add_argument('--outer-loot', type=float, required=True)

    p_ore = sub.add_parser('ore-daily', help='Expected daily ore income')
    p_ore.add_argument('--star-bonus', type=float, required=True)
    p_ore.add_argument('--war-ore', type=float, required=True)
    p_ore.add_argument('--snack-rate', type=float, default=SNACK_BONUS_RATE)

    p_ttm = sub.add_parser('ore-ttm', help='Time to max equipment and bottleneck ore')
    p_ttm.add_argument('--shiny-cost', type=float, required=True)
    p_ttm.add_argument('--glowy-cost', type=float, required=True)
    p_ttm.add_argument('--starry-cost', type=float, required=True)
    p_ttm.add_argument('--shiny-day', type=float, required=True)
    p_ttm.add_argument('--glowy-day', type=float, required=True)
    p_ttm.add_argument('--starry-day', type=float, required=True)

    p_cwl = sub.add_parser('cwl', help='Compare 4 Builder Potions vs 1 Hammer (120 medals)')
    p_cwl.add_argument('--builders', type=int, default=6)
    p_cwl.add_argument('--hammer-days', type=float, default=16.0)
    p_cwl.add_argument('--event-mult', type=float, default=1.0)
    p_cwl.add_argument('--gp-mult', type=float, default=1.0)

    p_helper = sub.add_parser('helper', help='Helper Hut +1h/day break-even days vs Goblin Builder')
    p_helper.add_argument('--gems', type=float, required=True)
    p_helper.add_argument('--event-mult', type=float, default=1.0)

    p_ranked = sub.add_parser('ranked', help='Expected Ranked Medals')
    p_ranked.add_argument('--t-offense', type=float, required=True)
    p_ranked.add_argument('--t-defense', type=float, required=True)
    p_ranked.add_argument('--t-league-max', type=float, required=True)
    p_ranked.add_argument('--m-league-max', type=float, required=True)

    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    if args.cmd == 'loot':
        out = {'loot_per_hour': round(loot_per_hour(args.t_attack, args.t_search, args.league_bonus, args.outer_loot), 2)}
    elif args.cmd == 'ore-daily':
        out = {'daily_ore': round(daily_ore_income(args.star_bonus, args.war_ore, args.snack_rate), 2)}
    elif args.cmd == 'ore-ttm':
        out = ore_time_to_max(
            args.shiny_cost, args.glowy_cost, args.starry_cost,
            args.shiny_day, args.glowy_day, args.starry_day,
        )
    elif args.cmd == 'cwl':
        out = cwl_potion_vs_hammer(args.builders, args.hammer_days, args.event_mult, args.gp_mult)
    elif args.cmd == 'helper':
        out = {'break_even_days': round(helper_break_even_days(args.gems, args.event_mult), 2)}
    else:
        out = {'ranked_medals': round(ranked_medals(args.t_offense, args.t_defense, args.t_league_max, args.m_league_max), 2)}
    print(json.dumps(out, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
