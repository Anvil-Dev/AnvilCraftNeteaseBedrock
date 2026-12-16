# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-or-later
"""铁砧锤方向选择，服务端校验一次性操作凭据。"""

import mod.client.extraClientApi as client_api


class HammerWheel(client_api.GetScreenNodeCls()):
    """使用六个方向按钮，中心按钮取消本次操作。"""

    def __init__(self, namespace, name, param):
        super(HammerWheel, self).__init__(namespace, name, param)
        self._params = param

    def Create(self):
        for index in range(7):
            button = self.GetBaseUIControl("/panel/face%d" % index).asButton()
            if index != 6 and index not in self._params["allowed"]:
                button.SetVisible(False)
                continue
            button.AddTouchEventParams({"isSwallow": True})
            button.SetButtonTouchUpCallback(lambda args, face=index: self._choose(face))

    def _choose(self, face):
        if face != 6:
            client_api.GetSystem("AnvilCraft", "Visuals").NotifyToServer("HammerDirection", {
                "playerId": client_api.GetLocalPlayerId(), "token": self._params["token"], "face": face})
        client_api.PopScreen()
