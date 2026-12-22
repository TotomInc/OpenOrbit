// Quest window: the list jumped back to the top after accepting or cancelling a quest (player report). The client draws the list again on
// every QuestListCommand, and that command is needed: it carries every quest's new state and the free slots. Before the reply to an accept or
// a cancel the server sends an old-protocol line (game.py):
//   0|OOQ|keep                 the quest list is about to be drawn again: keep its place
// NetConnectionHelper.OnData handles the line (the client does not know it): the places of the scroll lists on the screen are noted, and for
// KEEP seconds a list that falls back is put where it was, or at its new end if it got shorter (the list can be filled over several frames).
// A click or the mouse wheel means the player scrolls: the place is no longer held. The quest window's own classes are not used, so every
// list that is open and scrolled down at that moment is held; the others are not redrawn and do not move.
using System;
using System.Collections.Generic;
using BepInEx.Logging;
using DarkOrbit;
using HarmonyLib;
using UnityEngine;
using UnityEngine.UI;

namespace OpenOrbit;

static class QuestScroll
{
    internal static ManualLogSource Log;
    const string LINE = "0|OOQ|keep";
    const float KEEP = 1.5f;

    // the scrolled lists and their distance from the top (in the content's units)
    static readonly List<(ScrollRect list, float place)> held = new();
    static float until;

    internal static void Apply(Harmony h)
    {
        var target = AccessTools.Method(typeof(NetConnectionHelper), nameof(NetConnectionHelper.OnData));
        Plugin.Find(target);
        h.Patch(target, prefix: new HarmonyMethod(typeof(QuestScroll), nameof(Before)));
    }

    static bool Before(string cmd)
    {
        if (cmd != LINE)
            return true;
        try
        {
            held.Clear();
            until = Time.realtimeSinceStartup + KEEP;
            foreach (var list in UnityEngine.Object.FindObjectsOfType<ScrollRect>())
                if (list.vertical && list.content != null)
                {
                    float place = Place(list);
                    if (place > 1f)
                        held.Add((list, place));
                }
        }
        catch (Exception e)
        {
            held.Clear();
            Log?.LogError("quest list place: " + e);
        }
        return false;
    }

    // How far the list can scroll; 0 when it fits (or is empty while it is being filled)
    static float Room(ScrollRect list)
    {
        var view = list.viewport != null ? list.viewport : list.GetComponent<RectTransform>();
        return Mathf.Max(0f, list.content.rect.height - view.rect.height);
    }

    static float Place(ScrollRect list) => (1f - Mathf.Clamp01(list.verticalNormalizedPosition)) * Room(list);

    internal static void Hold()
    {
        if (held.Count == 0)
            return;
        if (Time.realtimeSinceStartup > until || Input.GetMouseButtonDown(0) || Input.mouseScrollDelta.y != 0f)
        {
            held.Clear();
            return;
        }
        try
        {
            foreach (var (list, place) in held)
            {
                if (list == null || list.content == null)
                    continue;                         // the window was closed
                float room = Room(list), wanted = Mathf.Min(place, room);
                if (room <= 0f || Place(list) >= wanted - 1f)
                    continue;
                list.StopMovement();
                list.verticalNormalizedPosition = 1f - wanted / room;
            }
        }
        catch (Exception e)
        {
            held.Clear();
            Log?.LogError("quest list place: " + e);
        }
    }
}

public class QuestScrollWatcher : MonoBehaviour
{
    public QuestScrollWatcher(IntPtr p) : base(p) { }

    void LateUpdate() => QuestScroll.Hold();
}
