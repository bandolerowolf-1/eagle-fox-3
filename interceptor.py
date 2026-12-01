"""Interceptor de peticiones: bloqueo de dominios en TODAS las subpeticiones (anuncios,
rastreadores, scripts maliciosos) y cabecera Global Privacy Control."""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor


class EagleInterceptor(QWebEngineUrlRequestInterceptor):
    # (host_bloqueado, url_de_la_pagina)
    blocked = pyqtSignal(str, str)

    def __init__(self, eagle, get_setting, parent=None) -> None:
        super().__init__(parent)
        self.eagle = eagle
        self.get = get_setting

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:  # hilo de red
        url = info.requestUrl()
        if url.scheme() not in ("http", "https", "ws", "wss"):
            return
        if self.get("send_gpc", True):
            info.setHttpHeader(b"Sec-GPC", b"1")
            info.setHttpHeader(b"DNT", b"1")
        if not (self.eagle.enabled() and self.get("block_trackers_subrequests", True)):
            return
        is_main = info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame
        if is_main:
            return  # las navegaciones las revisa BrowserPage con la pagina de aviso
        host = url.host().lower()
        if self.eagle.blocklist.match(host):
            info.block(True)
            self.eagle.requests_blocked += 1
            self.blocked.emit(host, info.firstPartyUrl().toString())
