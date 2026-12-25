---
title: Test a game
tags: [nero]
---

# Collect three stars in Star Trail

Goal: “Start a new round and collect three stars.” This computer test chooses a direction from the latest picture. It works with the included **Star Trail** example only. It does not control a PS5 game.

1. If you already completed [App pictures](App%20pictures.md), reuse its output folder. Otherwise, follow [App pictures](App%20pictures.md) through step 5. Open **pictures** inside that output folder, normally **button-check → pictures**. Sort the files by name. If you see no pictures, check the first error in Ubuntu and use [When something goes wrong](When%20something%20goes%20wrong.md).
2. Start with `passage-001-launch.png`. **Triangle** opens the map list. **Left** picks **Passage**. **Cross** starts the round. The mint square is the player. Gray blocks are walls. Gold squares are stars.
3. Step through the pictures with the arrow keys in Photos. The first **Circle** pauses the round. The next **Circle** resumes it. To stop a running test, press **Ctrl+C** in its Ubuntu window. To start over, choose a fresh output folder.
4. Check `passage-033-down.png` and `switchback-039-up.png` for **VICTORY**. Each map should end with three stars. The second round uses **Right** to pick **Switchback**.
5. Go up one level from **pictures** to the output folder. Open `timeline.json` in a text editor. Match each **action** to the **picture** in the same entry. A blank action (`null`) marks a new launch. Reading this history does not send any input.

If a star is missing, keep the final picture and the last action. Don't repeat a press on another app.

---

[← Find and fix a problem](Find%20and%20fix%20a%20problem.md) · [Guide index](Start%20Here.md) · [App pictures →](App%20pictures.md)
