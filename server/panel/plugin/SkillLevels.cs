// Extra skill levels (the server's skill_levels_extra setting). The client keeps the skill tree's levels and prices in its own data (skills.xml:
// SkillPattern.Levels and MaxLevel; TechgradeLevelPattern.Levels: the price per tier and grade), shows "level / highest level" from there and does
// not ask for a level past it (UIPilotSheetSystem.ItemOnClick). So the server sends the extra levels before the skill list, each time the skill tree
// page opens (skill_tree.client_levels), as old-protocol lines:
//   0|OOK|reset                                                   the client's own levels back
//   0|OOK|set|<skill>|<bonus>:<credits>:<seprom>:<points>,...     the levels after the skill's own highest one
// K1: NetConnectionHelper.OnData handles these lines (the client does not know them). A level points at its price by a grade in the skill's tier; the
// extra levels get grades of their own (GRADE + the level), which the skills of a tier share: a tier has one price per level.
using System;
using System.Collections.Generic;
using BepInEx.Logging;
using DarkOrbit;
using HarmonyLib;

namespace OpenOrbit;

static class SkillLevels
{
    internal static ManualLogSource Log;
    const string PREFIX = "0|OOK|";
    const int GRADE = 1000;

    // skills raised here and their own highest level (put back on reset)
    static readonly List<(SkillPattern skill, int levels)> raised = new();
    // tiers with prices added here and their own number of prices
    static readonly List<(TechgradeLevelPattern tier, int prices)> priced = new();

    internal static void Apply(Harmony h)
    {
        var target = AccessTools.Method(typeof(NetConnectionHelper), nameof(NetConnectionHelper.OnData));
        Plugin.Find(target);
        h.Patch(target, prefix: new HarmonyMethod(typeof(SkillLevels), nameof(Before)));
    }

    static bool Before(string cmd)
    {
        if (cmd == null || !cmd.StartsWith(PREFIX, StringComparison.Ordinal))
            return true;
        try
        {
            var f = cmd.Split('|');
            if (f[2] == "reset")
                Reset();
            else if (f[2] == "set" && f.Length >= 5)
                Set(f[3], f[4].Split(','));
        }
        catch (Exception e)
        {
            Log?.LogError("skill levels (" + cmd + "): " + e);
        }
        return false;
    }

    static void Set(string id, string[] rows)
    {
        var xml = Game.Scene.GetComponent<XMLComponent>();
        var skill = xml.GetSkillPattern(id);
        var tier = skill == null ? null : xml.GetTechgradeLevelPattern(skill.Techgrade);
        if (tier == null)
            throw new InvalidOperationException(id + " is not a skill");
        raised.Add((skill, skill.MaxLevel));
        if (!priced.Exists(x => x.tier.Pointer == tier.Pointer))
            priced.Add((tier, tier.Levels.Count));
        foreach (var row in rows)
        {
            var v = row.Split(':');
            int number = skill.MaxLevel + 1, grade = GRADE + number;
            if (tier.GetTechgradeLevelByGradeId(grade) == null)
            {
                var price = new TechgradeLevel();
                GameField.Set(price, nameof(TechgradeLevel.Grade), grade.ToString());
                price.Credits = int.Parse(v[1]);
                price.Seprom = int.Parse(v[2]);
                price.ResearchPoints = int.Parse(v[3]);
                tier.Levels.Add(price);
            }
            var level = new Level();
            level.Grade = grade;
            level.Value = int.Parse(v[0]);
            skill.Levels.Add(level);
            skill.MaxLevel = number;
        }
    }

    static void Reset()
    {
        foreach (var (skill, levels) in raised)
        {
            while (skill.Levels.Count > levels)
                skill.Levels.RemoveAt(skill.Levels.Count - 1);
            skill.MaxLevel = levels;
        }
        raised.Clear();
        foreach (var (tier, prices) in priced)
            while (tier.Levels.Count > prices)
                tier.Levels.RemoveAt(tier.Levels.Count - 1);
        priced.Clear();
    }
}
