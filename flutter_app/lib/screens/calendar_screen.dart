import "package:flutter/material.dart";

import "../api/api_client.dart";
import "../config.dart";
import "../data/calendar_tags.dart";

class CalendarScreen extends StatefulWidget {
  const CalendarScreen({super.key, required this.api});

  final ApiClient api;

  @override
  State<CalendarScreen> createState() => _CalendarScreenState();
}

class _CalendarScreenState extends State<CalendarScreen> {
  int _days = 3;
  int _maxDays = maxCalendarDays;
  Map<String, dynamic>? _plan;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    widget.api.calendarMaxDays().then((value) {
      if (!mounted) return;
      setState(() {
        _maxDays = value.clamp(1, maxCalendarDays);
        if (_days > _maxDays) _days = _maxDays;
      });
    }).catchError((_) {});
  }

  Future<void> _generate() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final today = DateTime.now();
      final start =
          "${today.year.toString().padLeft(4, "0")}-${today.month.toString().padLeft(2, "0")}-${today.day.toString().padLeft(2, "0")}";
      final plan = await widget.api.generateCalendar(days: _days, startDate: start);
      setState(() => _plan = plan);
    } catch (err) {
      setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _editSlot(Map<String, dynamic> slot) async {
    final slotId = (slot["id"] as num?)?.toInt();
    if (slotId == null) return;
    final genre = ValueNotifier<String>("${slot["genre"] ?? ""}");
    final mood = ValueNotifier<String>("${slot["mood"] ?? ""}");
    final request = TextEditingController(text: "${slot["free_request"] ?? ""}");
    final saved = await showModalBottomSheet<Map<String, String>>(
      context: context,
      isScrollControlled: true,
      builder: (context) {
        return Padding(
          padding: EdgeInsets.only(
            left: 20,
            right: 20,
            top: 20,
            bottom: 20 + MediaQuery.of(context).viewInsets.bottom,
          ),
          child: StatefulBuilder(
            builder: (context, setLocal) {
              return Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    "${slot["date"] ?? ""}  ${slot["slot"] ?? ""}",
                    style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
                  ),
                  const SizedBox(height: 8),
                  const Text("この枠だけのジャンル"),
                  Wrap(
                    spacing: 8,
                    children: [
                      for (final tag in calendarGenres)
                        ChoiceChip(
                          label: Text(tag.label),
                          selected: genre.value == tag.key,
                          onSelected: (value) => setLocal(() => genre.value = value ? tag.key : ""),
                        ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  const Text("この枠だけの気分"),
                  Wrap(
                    spacing: 8,
                    children: [
                      for (final tag in calendarMoods)
                        ChoiceChip(
                          label: Text(tag.label),
                          selected: mood.value == tag.key,
                          onSelected: (value) => setLocal(() => mood.value = value ? tag.key : ""),
                        ),
                    ],
                  ),
                  TextField(
                    controller: request,
                    decoration: const InputDecoration(
                      labelText: "この枠への自由リクエスト",
                      hintText: "例: 野菜多め、揚げ物なし",
                    ),
                  ),
                  const SizedBox(height: 12),
                  FilledButton(
                    onPressed: () => Navigator.pop(context, {
                      "genre": genre.value,
                      "mood": mood.value,
                      "free_request": request.text.trim(),
                    }),
                    child: const Text("この枠の献立を更新"),
                  ),
                ],
              );
            },
          ),
        );
      },
    );
    request.dispose();
    if (saved == null) return;
    try {
      final updated = await widget.api.updateCalendarSlot(
        slotId: slotId,
        genre: saved["genre"] ?? "",
        mood: saved["mood"] ?? "",
        freeRequest: saved["free_request"] ?? "",
      );
      setState(() {
        slot["genre"] = updated["genre"];
        slot["mood"] = updated["mood"];
        slot["free_request"] = updated["free_request"];
        slot["recipe"] = updated["recipe"];
        slot["recipe_name"] = updated["recipe_name"];
      });
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err.toString())));
    }
  }

  List<Map<String, dynamic>> get _slots {
    final raw = _plan?["slots"];
    if (raw is List) {
      return [for (final item in raw) if (item is Map) Map<String, dynamic>.from(item)];
    }
    return [];
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const Text("献立日数だけ先に決めます。ジャンルや気分は、できた枠をタップして枠ごとに指定します。"),
        Slider(
          value: _days.toDouble(),
          min: 1,
          max: _maxDays.toDouble(),
          divisions: _maxDays > 1 ? _maxDays - 1 : 1,
          label: "$_days日",
          onChanged: (value) => setState(() => _days = value.round().clamp(1, _maxDays)),
        ),
        FilledButton(
          onPressed: _busy ? null : _generate,
          child: Text(_busy ? "生成中..." : "$_days日分の献立を作る"),
        ),
        if (_error != null) Text(_error!, style: const TextStyle(color: Colors.red)),
        if ("${_plan?["combination_reason"] ?? _plan?["reason"] ?? ""}".isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Text("組み合わせの理由: ${_plan?["combination_reason"] ?? _plan?["reason"]}"),
          ),
        const SizedBox(height: 12),
        for (final slot in _slots)
          Card(
            child: ListTile(
              title: Text("${slot["date"] ?? ""}  ${slot["slot"] ?? ""}"),
              subtitle: Text(
                "${slot["recipe_name"] ?? slot["recipe"]?["name"] ?? "-"}\n"
                "${[
                  if ("${slot["genre"] ?? ""}".isNotEmpty) slot["genre"],
                  if ("${slot["mood"] ?? ""}".isNotEmpty) slot["mood"],
                  if ("${slot["free_request"] ?? ""}".isNotEmpty) slot["free_request"],
                ].join(" / ")}",
              ),
              isThreeLine: true,
              trailing: const Icon(Icons.tune),
              onTap: () => _editSlot(slot),
            ),
          ),
      ],
    );
  }
}
