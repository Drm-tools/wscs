<?xml version="1.0" encoding="UTF-8"?>
<ncl id="radio" xmlns="http://www.ncl.org.br/NCL3.0/EDTVProfile">
  <head/>
  <body>
    <port id="start" component="screen"/>
    <media id="settings" type="application/x-ginga-settings">
      <property name="service.currentKeyMaster" value="screen"/>
    </media>
    <media id="screen" src="scripts/radio.lua" type="application/x-ginga-NCLua">
      <property name="bounds" value="0%,0%,100%,100%"/>
      <property name="focusIndex" value="0"/>
    </media>
  </body>
</ncl>
