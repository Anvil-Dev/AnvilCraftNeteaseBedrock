# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""在网易客户端注册机器模型的方向同步。"""

import mod.client.extraClientApi as client_api

from anvilcraft_scripts.client.visual_events import VisualEvents
from anvilcraft_scripts.client.machine_panel import MachinePanel


class VisualsSystem(client_api.GetClientSystemCls()):

    def __init__(self, namespace, name):
        super(VisualsSystem, self).__init__(namespace, name)
        self._events = VisualEvents(client_api)
        self._events.listen(self)
        for event, callback in (("UiInitFinished", self._register),
                                ("StartDestroyBlockClientEvent", self._hit),
                                ("PlayerTryDestroyBlockClientEvent", self._hit)):
            self.ListenForEvent(client_api.GetEngineNamespace(), client_api.GetEngineSystemName(),
                                event, self, callback)
        self.ListenForEvent("AnvilCraft", "Impact", "MachinePanel", self, self._panel)
        self.ListenForEvent("AnvilCraft", "Impact", "HammerWheel", self, self._wheel)

    def _register(self, args):
        client_api.RegisterUI("AnvilCraft", "MachinePanel", "anvilcraft_scripts.client.machine_panel.MachinePanel",
                              "anvilcraft_machines.menu")
        client_api.RegisterUI("AnvilCraft", "HammerWheel", "anvilcraft_scripts.client.hammer_wheel.HammerWheel",
                              "anvilcraft_hammer.wheel")

    def _hit(self, args):
        player = client_api.GetLocalPlayerId()
        item = client_api.GetEngineCompFactory().CreateItem(player).GetCarriedItem() or {}
        if item.get("newItemName", item.get("itemName")) == "anvilcraft:anvil_hammer":
            args["cancel"] = True

    def _panel(self, args):
        screen = client_api.GetTopScreen()
        if isinstance(screen, MachinePanel):
            screen.refresh(args)
        else:
            client_api.PushScreen("AnvilCraft", "MachinePanel", args)

    def _wheel(self, args):
        client_api.PushScreen("AnvilCraft", "HammerWheel", args)

    def Destroy(self):
        self.UnListenAllEvents()
