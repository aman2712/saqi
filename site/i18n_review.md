# Translations in the demo chat

The demo chat (`site/demo.html`) shows two non-English messages: a Hindi voice-note reply for
the farm worker and an Arabic weekly summary for the owner. I drafted both with AI help, and
native speakers checked them on 8 December 2026.

The templates live in `site/js/i18n.js`. Each `{placeholder}` is filled in when the page
renders: numbers come from the engine and dates from the browser. All digits are Western
(0–9).

If you change any of these strings, have a native speaker check them again.

## Hindi (farm worker, voice note shown as text)

| ID | English | Hindi | Placeholders |
|---|---|---|---|
| hi.voiceQuestion | How long should I run the pump today? | आज पंप कितनी देर चलाना है? | – |
| hi.voiceReply (over) | Run the pump for {hours} h {minutes} min today. Yesterday you gave {pumped} m³ of water, and the trees needed {need} m³, which is {pct} % more than needed. | आज पंप {hours} घंटे {minutes} मिनट चलाइए। कल आपने {pumped} m³ पानी दिया, जबकि पेड़ों को {need} m³ चाहिए था, यानी {pct}% ज़्यादा। | hours, minutes, pumped, need, pct |
| hi.voiceReply (under) | … so they got {pct} % less than needed. | …, यानी {pct}% कम। | as above |

## Arabic (farm owner, weekly summary)

| ID | English | Arabic | Placeholders |
|---|---|---|---|
| ar.weekly line 1 | Weekly summary, {start} to {end}. | ملخص الأسبوع من {start} إلى {end}. | start, end (e.g. "7 ديسمبر") |
| ar.weekly line 2 (over) | The pump delivered {pumped} m³ and the palms needed {need} m³, {pct} % more than needed: about {extra} m³ of extra groundwater in one week. | ضخّت المضخة {pumped} م³، وكان النخيل يحتاج {need} م³، أي بزيادة {pct}٪، وهذا نحو {extra} م³ من المياه الجوفية الزائدة في أسبوع واحد. | pumped, need, pct, extra |
| ar.weekly line 2 (under) | … {pct} % less than needed: about {extra} m³ short in one week. | أي أقل من الحاجة بنسبة {pct}٪، بعجز نحو {extra} م³ في أسبوع واحد. | pct, extra |
| ar.weekly line 3 | Well water salinity: {ec} dS/m. | ملوحة ماء البئر: {ec} ديسيسيمنز/م. | ec |
| ar.weekly line 4 | Meter readings arrived on {days} of 7 days; {retakes} photo(s) had to be retaken because of sun glare. | وصلت قراءات العداد في {days} من 7 أيام، وعدد الصور التي أُعيد تصويرها بسبب انعكاس الشمس: {retakes}. | days, retakes |
| ar.weekly line 5 (over) | If the worker follows Saqi's daily pump times, the farm can save about {extra} m³ a week. | إذا اتّبع العامل أوقات التشغيل اليومية من ساقي، يمكن للمزرعة توفير نحو {extra} م³ أسبوعياً. | extra |
| ar.weekly line 5 (under) | Saqi's daily pump times will bring the palms up to their need. | أوقات التشغيل اليومية من ساقي ستوصل النخيل إلى حاجته من الماء. | – |

## Other Arabic text on the site

| Where | Text | Meaning |
|---|---|---|
| Header of every page, chat title | ساقي | "Saqi", the product name ("the one who waters") |

