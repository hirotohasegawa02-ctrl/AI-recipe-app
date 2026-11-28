import "package:flutter/material.dart";
import "package:flutter_riverpod/flutter_riverpod.dart";

import "../models/receipt_item.dart";
import "../providers/receipt_confirmation_provider.dart";

/// レシート読み込み後の在庫登録・確認画面。
/// AI予測の期限が最初から入っており、合っていれば下の1ボタンで登録する。
class ReceiptConfirmationScreen extends ConsumerWidget {
  const ReceiptConfirmationScreen({super.key});

  static String formatDay(DateTime day) {
    return "${day.month}/${day.day}";
  }

  Future<void> _pickDate(
    BuildContext context,
    WidgetRef ref,
    ReceiptDraftItem item,
  ) async {
    final now = DateTime.now();
    final initial = item.expirationDate ?? now.add(const Duration(days: 7));
    final picked = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(now.year, now.month, now.day),
      lastDate: now.add(const Duration(days: 365 * 2)),
      helpText: "賞味期限",
      cancelText: "キャンセル",
      confirmText: "この日にする",
    );
    if (picked == null) return;
    ref.read(receiptConfirmationProvider.notifier).updateExpirationDate(item.id, picked);
  }

  Future<void> _confirm(BuildContext context, WidgetRef ref) async {
    final count = ref.read(receiptConfirmationProvider.notifier).confirmAll();
    if (!context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text("$count件を在庫に登録しました")),
    );
    Navigator.of(context).maybePop();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final items = ref.watch(receiptConfirmationProvider);
    final theme = Theme.of(context);
    final perishableCount = items.where((item) => item.isPerishable).length;

    return Scaffold(
      appBar: AppBar(
        title: const Text("レシートの確認"),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 120),
        children: [
          Text(
            "AIが読んだ内容です。期限がだいたい合っていれば、何も触らずに登録できます。",
            style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.onSurfaceVariant),
          ),
          const SizedBox(height: 4),
          Text(
            "生鮮 $perishableCount件は期限を目立たせています。調味料・根菜はアラート対象外です。",
            style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
          ),
          const SizedBox(height: 16),
          for (final item in items) ...[
            _ReceiptItemCard(
              item: item,
              onPickDate: () => _pickDate(context, ref, item),
            ),
            const SizedBox(height: 10),
          ],
        ],
      ),
      bottomNavigationBar: Material(
        elevation: 8,
        color: theme.colorScheme.surface,
        child: SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
            child: FilledButton(
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(56),
                textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
              ),
              onPressed: items.isEmpty ? null : () => _confirm(context, ref),
              child: Text("この内容で在庫に登録（全${items.length}件）"),
            ),
          ),
        ),
      ),
    );
  }
}

class _ReceiptItemCard extends StatelessWidget {
  const _ReceiptItemCard({
    required this.item,
    required this.onPickDate,
  });

  final ReceiptDraftItem item;
  final VoidCallback onPickDate;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final hot = item.isPerishable;
    return Card(
      elevation: 0,
      color: hot ? const Color(0xFFFFF6EC) : theme.colorScheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(
          color: hot ? const Color(0xFFE8A15A) : theme.colorScheme.outlineVariant,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 12, 12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    item.name,
                    style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    [
                      item.quantityLabel,
                      if (item.origin.isNotEmpty) item.origin,
                    ].join(" ／ "),
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurfaceVariant,
                    ),
                  ),
                  if (!hot) ...[
                    const SizedBox(height: 6),
                    Text(
                      "約1ヶ月 · 期限アラート対象外",
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: theme.colorScheme.outline,
                      ),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(width: 8),
            if (hot)
              _ExpiryChip(
                label: item.expirationDate == null
                    ? "期限を指定"
                    : ReceiptConfirmationScreen.formatDay(item.expirationDate!),
                emphasized: true,
                onTap: onPickDate,
              )
            else
              TextButton(
                onPressed: onPickDate,
                child: Text(
                  item.expirationDate == null
                      ? "指定する"
                      : ReceiptConfirmationScreen.formatDay(item.expirationDate!),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _ExpiryChip extends StatelessWidget {
  const _ExpiryChip({
    required this.label,
    required this.onTap,
    this.emphasized = false,
  });

  final String label;
  final VoidCallback onTap;
  final bool emphasized;

  @override
  Widget build(BuildContext context) {
    final color = emphasized ? const Color(0xFFC45C12) : Theme.of(context).colorScheme.primary;
    return Material(
      color: Colors.white,
      shape: StadiumBorder(side: BorderSide(color: color, width: 1.4)),
      child: InkWell(
        onTap: onTap,
        customBorder: const StadiumBorder(),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.event, size: 16, color: color),
              const SizedBox(width: 6),
              Text(
                label,
                style: TextStyle(
                  color: color,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
