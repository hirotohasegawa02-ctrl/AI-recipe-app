class CalendarTag {
  const CalendarTag({required this.key, required this.label});

  final String key;
  final String label;
}

const calendarGenres = [
  CalendarTag(key: "和食", label: "和食"),
  CalendarTag(key: "洋食", label: "洋食"),
  CalendarTag(key: "中華", label: "中華"),
  CalendarTag(key: "エスニック", label: "エスニック"),
];

const calendarMoods = [
  CalendarTag(key: "ガッツリ", label: "ガッツリ"),
  CalendarTag(key: "さっぱり", label: "さっぱり"),
  CalendarTag(key: "時短", label: "時短"),
  CalendarTag(key: "ヘルシー", label: "ヘルシー"),
  CalendarTag(key: "こってり", label: "こってり"),
];
