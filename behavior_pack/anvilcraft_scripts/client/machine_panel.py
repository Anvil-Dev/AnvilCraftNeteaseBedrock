# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""按服务器生成的分页列表展示机器操作。"""

import mod.client.extraClientApi as client_api


class MachinePanel(client_api.GetScreenNodeCls()):
    def __init__(self, namespace, name, param):
        super(MachinePanel, self).__init__(namespace, name, param)
        self.params = param

    def Create(self):
        self.GetBaseUIControl("/panel/title").asLabel().SetText(self.params["title"])
        labels = self.params["labels"]
        for index in range(9):
            button = self.GetBaseUIControl("/panel/action%d" % index).asButton()
            if index < 8 and index >= len(labels):
                button.SetVisible(False)
                continue
            button.AddTouchEventParams({"isSwallow": True})
            button.SetButtonTouchUpCallback(lambda args, i=index: self.choose(i))
            if index < 8:
                self.GetBaseUIControl("/panel/action%d/caption" % index).asLabel().SetText(labels[index])

    def choose(self, index):
        client_api.PopScreen()
        if index < 8:
            client_api.GetSystem("AnvilCraft", "Visuals").NotifyToServer("MachineAction", {
                "playerId": client_api.GetLocalPlayerId(), "token": self.params["token"], "index": index})
