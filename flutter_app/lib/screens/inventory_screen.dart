import "package:flutter/material.dart";

import "../api/api_client.dart";
import "../data/quick_staples.dart";
import "receipt_confirmation_screen.dart";

class InventoryScreen extends StatefulWidget {
  const InventoryScreen({super.key, required this.api});

  final ApiClient api;

  @override
  State<InventoryScreen> createState() => _InventoryScreenState();
}

class _InventoryScreenState extends State<InventoryScreen> {
  List<dynamic> _items = [];
  List<dynamic> _prepared = [];
  String? _error;
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  Future<void> _reload() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final items = await widget.api.inventory();
      final prepared = await widget.api.preparedMeals();
      setState(() {
        _items = items;
        _prepared = prepared;
      });
    } catch (err) {
      setState(() => _error = err.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _add(QuickStaple staple) async {
    try {
      await widget.api.addStaple(
        staple.id,
        quantity: staple.unit == "g" ? 300 : 1,
        unit: staple.unit,
      );
      await _reload();
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err.toString())));
    }
  }

  Future<void> _eatPrepared(int id) async {
    final controller = TextEditingController();
    final memo = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text("食べた！メモ"),
        content: TextField(
          controller: controller,
          maxLines: 4,
          decoration: const InputDecoration(
            hintText: "味・量・難易度・次に直したいことなど、ひとつのメモにまとめてください",
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, ""), child: const Text("スキップ")),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text("記録する"),
          ),
        ],
      ),
    );
    controller.dispose();
    if (memo == null) return;
    try {
      await widget.api.eatPreparedMeal(id, memo: memo);
      await _reload();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text("1食分食べました。メモはレシピ履歴から確認できます。")),
      );
    } catch (err) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err.toString())));
    }
  }

  @override
  Widget build(BuildContext context) {
    return RefreshIndicator(
      onRefresh: _reload,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          FilledButton.tonalIcon(
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute(
                  builder: (_) => const ReceiptConfirmationScreen(),
                ),
              );
            },
            icon: const Icon(Icons.receipt_long_outlined),
            label: const Text("レシート確認（モック）"),
          ),
          const SizedBox(height: 16),
          const Text("クイック追加", style: TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final staple in quickStaples)
                ActionChip(
                  label: Text("${staple.emoji} ${staple.name}"),
                  onPressed: () => _add(staple),
                ),
            ],
          ),
          const SizedBox(height: 16),
          if (_prepared.isNotEmpty) ...[
            const Text("料理在庫（作り置き）", style: TextStyle(fontWeight: FontWeight.bold)),
            const Text("1食分ずつ食べると残数が減ります"),
            for (final raw in _prepared)
              ListTile(
                title: Text("${raw["recipe_name"] ?? ""}"),
                subtitle: Text("残り ${raw["servings_left"] ?? 0}${raw["unit"] ?? "食分"}"),
                trailing: FilledButton(
                  onPressed: () => _eatPrepared((raw["id"] as num).toInt()),
                  child: const Text("1食分食べる"),
                ),
              ),
            const SizedBox(height: 16),
          ],
          const Text("冷蔵庫", style: TextStyle(fontWeight: FontWeight.bold)),
          const Text("食材名と個数だけ表示します（金額は家計簿側で保持）"),
          if (_loading) const LinearProgressIndicator(),
          if (_error != null) Text(_error!, style: const TextStyle(color: Colors.red)),
          if (_items.isEmpty && !_loading) const Text("在庫はまだありません"),
          for (final raw in _items)
            ListTile(
              title: Text("${raw["name"] ?? raw["display_name"] ?? ""}"),
              trailing: Text(
                "${raw["quantity"] ?? ""}${raw["unit"] ?? ""}",
                style: const TextStyle(fontSize: 16),
              ),
            ),
        ],
      ),
    );
  }
}
