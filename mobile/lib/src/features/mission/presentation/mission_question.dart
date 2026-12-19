part of 'mission_screen.dart';

class _Question extends StatefulWidget {
  const _Question({
    super.key,
    required this.state,
    required this.controller,
    required this.showTimer,
    required this.explain,
  });
  final MissionState state;
  final MissionController controller;
  final bool showTimer;
  final VoidCallback explain;
  @override
  State<_Question> createState() => _QuestionState();
}

class _QuestionState extends State<_Question> {
  final selected = <String>{};
  String text = '';
  String? unit;
  final panel = GlobalKey();
  PublicQuestion get q => widget.state.item!.question;
  bool get multi =>
      q.questionType == PublicQuestionQuestionTypeEnum.multipleChoice;
  bool get numeric => q.questionType == PublicQuestionQuestionTypeEnum.numeric;
  bool get locked =>
      widget.state.busy ||
      widget.state.pending ||
      widget.state.feedback != null;
  @override
  void initState() {
    super.initState();
    final saved = widget.state.answer;
    if (saved != null) {
      selected.addAll((saved['option_keys'] as List?)?.cast<String>() ?? []);
      text = (saved['text'] ?? saved['value'] ?? '').toString();
      unit = saved['unit'] as String?;
    }
  }

  @override
  void didUpdateWidget(_Question oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.state.feedback == null && widget.state.feedback != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final target = panel.currentContext;
        if (target != null) Scrollable.ensureVisible(target, alignment: 0.6);
      });
    }
  }

  Map<String, dynamic>? get answer {
    final config = q.responseConfig;
    if (numeric) {
      if (double.tryParse(text.trim())?.isFinite != true) return null;
      return {
        'type': 'numeric',
        'value': text.trim(),
        if (unit != null) 'unit': unit,
      };
    }
    if (q.questionType == PublicQuestionQuestionTypeEnum.shortAnswer) {
      if (text.trim().isEmpty) return null;
      return {'type': 'short_answer', 'text': text.trim()};
    }
    if (!multi &&
        q.questionType != PublicQuestionQuestionTypeEnum.singleChoice) {
      return null;
    }
    if (selected.length < (config.minSelections.orElse(null) ?? 1) ||
        selected.length >
            (config.maxSelections.orElse(null) ?? q.options.length)) {
      return null;
    }
    return {
      'type': multi ? 'multiple_choice' : 'single_choice',
      'option_keys': selected.toList(),
    };
  }

  @override
  Widget build(BuildContext context) {
    final state = widget.state;
    final m = state.manifest!.mission;
    final item = state.item!;
    final feedback = state.feedback;
    final config = q.responseConfig;
    final repair =
        feedback?.repairAction ==
            AttemptResultRepairActionEnum.repairInserted &&
        item.missionType != MissionItemResponseMissionTypeEnum.repair;
    final count =
        m.completedItemCount +
        (feedback == null || item.result != null ? 0 : 1);
    // A confirmed insertion adds one question to the prior manifest.
    final total = m.plannedItemCount + (repair && item.result == null ? 1 : 0);
    final protected = feedback == null
        ? m.protectedCount.orElse(null)
        : feedback.protectedCount.orElse(null);
    final progress = protected == null
        ? '$count of $total complete'
        : 'Memories protected $protected of $total';
    return Column(
      children: [
        Expanded(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _Panel(
                  children: [
                    Wrap(
                      alignment: WrapAlignment.spaceBetween,
                      spacing: 8,
                      children: [
                        Text(
                          _title(item.missionType.name),
                          style: MemoraTypography.bodyStrong,
                        ),
                        Text(progress),
                        if (widget.showTimer && feedback == null)
                          const _Elapsed(),
                      ],
                    ),
                    LinearProgressIndicator(
                      value: (count / total).clamp(0, 1),
                      semanticsLabel: 'Mission progress, $progress',
                      minHeight: 6,
                      borderRadius: MemoraRadii.control,
                      color: MemoraColors.brandPrimary,
                      backgroundColor: MemoraColors.borderDefault,
                    ),
                    _Heading(q.prompt),
                    for (final media in q.media)
                      _MissionImage(
                        key: ValueKey(media.mediaId),
                        alt: media.altText,
                        url: item.mediaLinks.orElse(null)?.urls[media.mediaId],
                      ),
                    if (q.options.isNotEmpty) ...[
                      Text(
                        multi ? 'Select all that apply.' : 'Select one answer.',
                      ),
                      LayoutBuilder(
                        builder: (context, box) {
                          final two =
                              box.maxWidth >= 320 &&
                              MediaQuery.textScalerOf(context).scale(16) <=
                                  18 &&
                              q.options.every(
                                (o) => o.displayText.length <= 14,
                              );
                          return Wrap(
                            spacing: 12,
                            runSpacing: 12,
                            children: [
                              for (final option in q.options)
                                SizedBox(
                                  width: two
                                      ? (box.maxWidth - 12) / 2
                                      : box.maxWidth,
                                  child: _option(option),
                                ),
                            ],
                          );
                        },
                      ),
                    ] else if (numeric ||
                        q.questionType ==
                            PublicQuestionQuestionTypeEnum.shortAnswer) ...[
                      TextFormField(
                        initialValue: text,
                        readOnly: locked,
                        maxLength: config.maxCharacters.orElse(null),
                        keyboardType: numeric
                            ? const TextInputType.numberWithOptions(
                                decimal: true,
                                signed: true,
                              )
                            : TextInputType.text,
                        autocorrect: false,
                        enableSuggestions: false,
                        decoration: InputDecoration(
                          labelText: numeric ? 'Numeric answer' : 'Your answer',
                          hintText: config.inputHint.orElse(null),
                          filled: true,
                          fillColor: Colors.white,
                          errorText:
                              numeric && text.isNotEmpty && answer == null
                              ? 'Enter a number.'
                              : null,
                        ),
                        onChanged: (value) => setState(() => text = value),
                      ),
                      if (numeric && config.unitOptions.isNotEmpty)
                        DropdownButtonFormField<String>(
                          initialValue: unit,
                          isExpanded: true,
                          decoration: const InputDecoration(labelText: 'Unit'),
                          items: [
                            for (final u in config.unitOptions)
                              DropdownMenuItem(value: u, child: Text(u)),
                          ],
                          onChanged: locked
                              ? null
                              : (v) => setState(() => unit = v),
                        ),
                    ] else
                      const Text(
                        'This format is unavailable. You can skip this question.',
                      ),
                    Text(q.trustLabel, style: MemoraTypography.body),
                  ],
                ),
                if (feedback == null && !state.pending)
                  TextButton(
                    onPressed: locked
                        ? null
                        : () => widget.controller.submit(null),
                    child: const Text('Skip question'),
                  ),
                if (feedback != null)
                  Padding(
                    key: panel,
                    padding: const EdgeInsets.only(top: 16),
                    child: _feedback(feedback, repair),
                  ),
              ],
            ),
          ),
        ),
        if (!state.pending && state.message == null)
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
            child: MemoraButton(
              label: feedback == null
                  ? 'Check answer'
                  : repair
                  ? 'Try a repair question'
                  : feedback.canComplete
                  ? 'Finish mission'
                  : 'Next memory',
              isLoading: state.busy,
              onPressed: state.busy
                  ? null
                  : feedback != null
                  ? widget.controller.next
                  : answer == null
                  ? null
                  : () => widget.controller.submit(answer),
            ),
          ),
        if (state.pending && state.busy)
          Padding(
            padding: const EdgeInsets.all(20),
            child: Semantics(
              liveRegion: true,
              child: const Text('Sending response…'),
            ),
          ),
      ],
    );
  }

  Widget _option(PublicQuestionOption option) {
    final value = selected.contains(option.optionKey);
    void toggle() {
      if (locked) return;
      setState(() {
        if (!multi) selected.clear();
        if (multi && value) {
          selected.remove(option.optionKey);
        } else if (selected.length <
            (q.responseConfig.maxSelections.orElse(null) ?? q.options.length)) {
          selected.add(option.optionKey);
        }
      });
    }

    return Semantics(
      checked: value,
      inMutuallyExclusiveGroup: !multi,
      enabled: !locked,
      onTap: locked ? null : toggle,
      label: option.displayText,
      excludeSemantics: true,
      child: Material(
        color: value
            ? MemoraColors.controlSelected
            : MemoraColors.quizOptionRest,
        shape: RoundedRectangleBorder(
          borderRadius: MemoraRadii.control,
          side: BorderSide(
            color: value ? MemoraColors.textSecondary : Colors.transparent,
            width: 2,
          ),
        ),
        child: InkWell(
          borderRadius: MemoraRadii.control,
          onTap: locked ? null : toggle,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 56),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  Icon(
                    multi
                        ? (value
                              ? Icons.check_box
                              : Icons.check_box_outline_blank)
                        : (value
                              ? Icons.radio_button_checked
                              : Icons.radio_button_off),
                    size: 21,
                    color: MemoraColors.textSecondary,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      option.displayText,
                      style: MemoraTypography.bodyStrong,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _feedback(AttemptResult f, bool repair) {
    final recalled = f.outcome == AttemptResultOutcomeEnum.recalled;
    final weak = f.outcome == AttemptResultOutcomeEnum.weak;
    final heading = switch (f.outcome) {
      AttemptResultOutcomeEnum.recalled
          when widget.state.item!.missionType ==
              MissionItemResponseMissionTypeEnum.repair =>
        'Memory repaired',
      AttemptResultOutcomeEnum.recalled => 'Memory protected',
      AttemptResultOutcomeEnum.weak => 'Weak memory found',
      AttemptResultOutcomeEnum.partial => 'Partly recalled',
      AttemptResultOutcomeEnum.skipped => 'Question skipped',
      _ => 'This answer needs review',
    };
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: recalled ? MemoraColors.surfaceMint : MemoraColors.surfaceSoft,
        borderRadius: MemoraRadii.control,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 10,
        children: [
          Semantics(
            liveRegion: true,
            child: Row(
              children: [
                Icon(
                  recalled ? Icons.verified_outlined : Icons.info_outline,
                  color: recalled
                      ? MemoraColors.feedbackPositive
                      : MemoraColors.textSecondary,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(heading, style: MemoraTypography.sectionTitle),
                ),
              ],
            ),
          ),
          if (weak && repair) const Text("Let's repair it now."),
          if (weak && (selected.isNotEmpty || text.isNotEmpty))
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.edit_outlined),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    "Your answer · ${selected.isEmpty ? [text, ?unit].join(' ') : q.options.where((o) => selected.contains(o.optionKey)).map((o) => o.displayText).join(', ')}",
                  ),
                ),
              ],
            ),
          if (f.feedback != '$heading.' &&
              !(recalled && f.feedback == 'Memory protected.') &&
              !(weak && f.feedback.startsWith(heading)))
            Text(f.feedback),
          if (f.influenceLimited)
            const Text(
              'This result has limited impact on your review schedule.',
            ),
          if (f.expectedAnswer.orElse(null) case final String expected
              when weak)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.check_circle_outline),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Expected answer · $expected',
                    style: MemoraTypography.bodyStrong,
                  ),
                ),
              ],
            ),
          if (weak && f.explanation != null) Text(f.explanation!),
          if (f.explanation != null && f.explanationAvailable)
            TextButton(
              onPressed: widget.explain,
              child: const Text('Explain answer'),
            ),
        ],
      ),
    );
  }
}

class _Elapsed extends StatefulWidget {
  const _Elapsed();
  @override
  State<_Elapsed> createState() => _ElapsedState();
}

class _ElapsedState extends State<_Elapsed> {
  late final Timer timer;
  @override
  void initState() {
    super.initState();
    timer = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
  }

  @override
  void dispose() {
    timer.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Text(
    'Elapsed ${timer.tick ~/ 60}:${(timer.tick % 60).toString().padLeft(2, '0')}',
  );
}
