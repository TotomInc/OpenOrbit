// Clicking a unit among overlapping ones (player report 2026-12-19). The client takes the first collider along the click ray
// (OperaComponentSystem.Update in 3D, Opera2DComponentSystem.GetMouseLeftButtonDown in 2D); game.xml's clickPriority is read but never used.
// A Battleray (click radius 100) hides its Interceptors (30), and the player's own P.E.T. beside the ship takes clicks meant for aliens.
// On the frame of a click the colliders that should lose are switched off while the client looks for its target:
//   - ships (aliens, players) win over everything below; among ships the smallest click radius wins;
//   - then another player's P.E.T., then boxes (bonus, cargo, Assembly drops), then the player's own P.E.T., last the map's ores
//     (player report: a cargo box or a resource behind a Cubikon took the clicks meant for the Cubikon).
// The server names boxes and ores by the start of their hash (world.py BOX_HASH, ORE_HASH). Any other unit (station module, beacon ...)
// has no rank: in front it keeps the click, only the own P.E.T. loses to it. A unit that is alone under the cursor is selected as before.
using System;
using System.Collections.Generic;
using DarkOrbit;
using HarmonyLib;
using UnityEngine;

namespace OpenOrbit;

static class ClickTarget
{
    internal static BepInEx.Logging.ManualLogSource Log;
    const string BoxHash = "box-", OreHash = "ore-";       // world.py BOX_HASH, ORE_HASH
    const int NoRank = -1, Ship = 0, OtherPet = 1, Box = 2, OwnPet = 3, Ore = 4;     // the lowest rank wins
    static readonly List<Collider> off = new();
    static readonly List<Collider2D> off2D = new();
    static bool stopped;                                   // after an error, for this session only: the client's own choice

    public static void Apply(Harmony h)
    {
        var click = AccessTools.DeclaredMethod(typeof(OperaComponentSystem), nameof(OperaComponentSystem.Update));
        var click2D = AccessTools.DeclaredMethod(typeof(Opera2DComponentSystem), nameof(Opera2DComponentSystem.GetMouseLeftButtonDown));
        Plugin.Find(click, click2D);
        h.Patch(click, prefix: new HarmonyMethod(typeof(ClickTarget), nameof(Before)), postfix: new HarmonyMethod(typeof(ClickTarget), nameof(Restore)));
        h.Patch(click2D, prefix: new HarmonyMethod(typeof(ClickTarget), nameof(Before2D)), postfix: new HarmonyMethod(typeof(ClickTarget), nameof(Restore)));
    }

    static void Before()
    {
        Restore();                                         // left over if the client threw during the last click
        if (stopped || !Input.GetMouseButtonDown(0) || MapInfo.Camera == null)
            return;
        try
        {
            var hits = new List<(UnitObject, float, Action)>();
            foreach (var hit in Physics.RaycastAll(MapInfo.Camera.ScreenPointToRay(Input.mousePosition), float.MaxValue))
            {
                var c = hit.collider;
                hits.Add((c.gameObject.GetComponentInParent<UnitObject>(), hit.distance, () => { c.enabled = false; off.Add(c); }));
            }
            Choose(hits);
        }
        catch (Exception e)
        {
            Stop(e);
        }
    }

    static void Before2D()
    {
        Restore();
        if (stopped || MapInfo.Camera == null)
            return;
        try
        {
            var p = MapInfo.Camera.ScreenToWorldPoint(Input.mousePosition);
            var hits = new List<(UnitObject, float, Action)>();
            foreach (var hit in Physics2D.RaycastAll(new Vector2(p.x, p.y), Vector2.down, 100f))
            {
                var c = hit.collider;
                hits.Add((c.gameObject.GetComponentInParent<UnitObject>(), hit.distance, () => { c.enabled = false; off2D.Add(c); }));
            }
            Choose(hits);
        }
        catch (Exception e)
        {
            Stop(e);
        }
    }

    static void Choose(List<(UnitObject unit, float distance, Action disable)> hits)
    {
        hits.RemoveAll(x => x.unit == null);
        if (hits.Count < 2)
            return;
        hits.Sort((a, b) => a.distance.CompareTo(b.distance));
        var units = Game.ZoneScene.GetComponent<UnitComponent>();
        var rows = new List<(int rank, int radius, Action disable)>();
        foreach (var (o, _, disable) in hits)
        {
            var u = units.Get(o.GetComponent<UnitInfoBind>().unitId);
            int rank = Rank(u);
            rows.Add((rank, rank is Ship or OtherPet or OwnPet ? u.Config.ClickRadius : 0, disable));
        }
        int best = rows.FindIndex(r => r.rank != OwnPet);  // what the client would take without the own P.E.T.
        if (best < 0)
            return;
        if (rows[best].rank != NoRank)
        {
            best = rows.FindIndex(r => r.rank != NoRank);
            for (int i = best + 1; i < rows.Count; i++)
                if (rows[i].rank != NoRank && (rows[i].rank, rows[i].radius).CompareTo((rows[best].rank, rows[best].radius)) < 0)
                    best = i;
        }
        for (int i = 0; i < best; i++)
            rows[i].disable();
    }

    static int Rank(Unit u)
    {
        if (u == null)
            return NoRank;
        if (u.IsShip())
            return !u.IsPet() ? Ship : u.GetComponent<InfoComponent>().UnitInfo.TryCast<PetInfo>()?.OwnerID == Hero.UserId ? OwnPet : OtherPet;
        string hash = u.Hash;
        return hash == null ? NoRank : hash.StartsWith(BoxHash, StringComparison.Ordinal) ? Box
            : hash.StartsWith(OreHash, StringComparison.Ordinal) ? Ore : NoRank;
    }

    static void Restore()
    {
        foreach (var c in off)
            if (c != null)
                c.enabled = true;
        foreach (var c in off2D)
            if (c != null)
                c.enabled = true;
        off.Clear();
        off2D.Clear();
    }

    static void Stop(Exception e)
    {
        Restore();
        stopped = true;
        Log.LogError("click target: " + e);
    }
}
