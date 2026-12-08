// Message templates for the demo chat. Numbers are filled in by the engine at render time.
//
// Every non-English template here is listed in site/i18n_review.md and has been checked by a
// native speaker. Re-check any string you change. Digits are Western (0-9) in every language
// for now; the reviewers should say whether Arabic-Indic or Devanagari digits read better.

export const T = {
  en: {
    voiceQuestion: () => "How long should I run the pump today?",
    voiceReply: (v) =>
      `Run the pump for ${v.hours} h ${String(v.minutes).padStart(2, "0")} min today. ` +
      `Yesterday you gave ${v.pumped} m³ of water, and the trees needed ${v.need} m³` +
      (v.over ? `, which is ${v.pct} % more than needed.` : `, so they got ${v.pct} % less than needed.`),
    weekly: (s) =>
      `Weekly summary, ${s.start} to ${s.end}. ` +
      `The pump delivered ${s.pumped} m³ and the palms needed ${s.need} m³, ` +
      (s.over ? `${s.pct} % more than needed: about ${s.extra} m³ of extra groundwater in one week. `
              : `${s.pct} % less than needed: about ${s.extra} m³ short in one week. `) +
      `Well water salinity: ${s.ec} dS/m. ` +
      `Meter readings arrived on ${s.days} of 7 days; ${s.retakes} photo(s) had to be retaken because of sun glare. ` +
      (s.over ? `If the worker follows Saqi's daily pump times, the farm can save about ${s.extra} m³ a week.`
              : "Saqi's daily pump times will bring the palms up to their need."),
  },

  // Hindi: for the farm worker. Checked by a native speaker.
  hi: {
    voiceQuestion: () => "आज पंप कितनी देर चलाना है?",
    voiceReply: (v) =>
      `आज पंप ${v.hours} घंटे ${v.minutes} मिनट चलाइए। ` +
      `कल आपने ${v.pumped} m³ पानी दिया, जबकि पेड़ों को ${v.need} m³ चाहिए था` +
      (v.over ? `, यानी ${v.pct}% ज़्यादा।` : `, यानी ${v.pct}% कम।`),
  },

  // Arabic: for the farm owner. Checked by a native speaker.
  ar: {
    weekly: (s) =>
      `ملخص الأسبوع من ${s.start} إلى ${s.end}.\n` +
      `ضخّت المضخة ${s.pumped} م³، وكان النخيل يحتاج ${s.need} م³، ` +
      (s.over ? `أي بزيادة ${s.pct}٪، وهذا نحو ${s.extra} م³ من المياه الجوفية الزائدة في أسبوع واحد.\n`
              : `أي أقل من الحاجة بنسبة ${s.pct}٪، بعجز نحو ${s.extra} م³ في أسبوع واحد.\n`) +
      `ملوحة ماء البئر: ${s.ec} ديسيسيمنز/م.\n` +
      `وصلت قراءات العداد في ${s.days} من 7 أيام، وعدد الصور التي أُعيد تصويرها بسبب انعكاس الشمس: ${s.retakes}.\n` +
      (s.over ? `إذا اتّبع العامل أوقات التشغيل اليومية من ساقي، يمكن للمزرعة توفير نحو ${s.extra} م³ أسبوعياً.`
              : "أوقات التشغيل اليومية من ساقي ستوصل النخيل إلى حاجته من الماء."),
  },
};
