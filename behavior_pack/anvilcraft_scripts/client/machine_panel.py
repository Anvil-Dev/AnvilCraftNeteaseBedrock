# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""按服务器生成的分页列表展示机器操作。"""

import mod.client.extraClientApi as client_api


class MachinePanel(client_api.GetScreenNodeCls()):
    def __init__(self, namespace, name, param):
        super(MachinePanel, self).__init__(namespace, name, param)
        self.params = param
        self._created = False

    def Create(self):
        for index in range(9):
            button = self.GetBaseUIControl("/panel/action%d" % index).asButton()
            button.AddTouchEventParams({"isSwallow": True})
            button.SetButtonTouchUpCallback(lambda args, i=index: self.choose(i))
        self._created = True
        self.refresh(self.params)

    def refresh(self, params):
        """用同一页的最新凭据和库存更新已经打开的界面。"""
        self.params = params
        if not self._created:
            return
        self.GetBaseUIControl("/panel/title").asLabel().SetText(params["title"])
        labels = params["labels"]
        for index in range(8):
            visible = index < len(labels)
            self.GetBaseUIControl("/panel/action%d" % index).SetVisible(visible)
            label = self.GetBaseUIControl("/panel/caption%d" % index).asLabel()
            label.SetVisible(visible)
            if visible:
                label.SetText(labels[index])

    def choose(self, index):
        if index == 8:
            client_api.PopScreen()
        else:
            client_api.GetSystem("AnvilCraft", "Visuals").NotifyToServer("MachineAction", {
                "playerId": client_api.GetLocalPlayerId(), "token": self.params["token"], "index": index})
