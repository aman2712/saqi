"""Saqi's WhatsApp bot: Twilio webhook, conversation state, storage and reply generation.

The bot re-uses the existing engine (`saqi.water_need`, `saqi.salinity`, `saqi.et0`) and the
meter reader with its validation (`saqi.meter_reader`, `saqi.validation`, `saqi.farm_state`)
unchanged. A language model is used only to work out what free text means and to phrase the
engine's numbers; every number in a reply is filled in by code and checked by
`saqi.bot.grounding` before it is sent.
"""
