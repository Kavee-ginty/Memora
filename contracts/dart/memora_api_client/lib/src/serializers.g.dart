// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'serializers.dart';

// **************************************************************************
// BuiltValueGenerator
// **************************************************************************

Serializers _$serializers = (Serializers().toBuilder()
      ..add(AccessibilityPreferences.serializer)
      ..add(AccountStatus.serializer)
      ..add(ActiveMissionSummary.serializer)
      ..add(ActiveMissionSummaryStatusEnum.serializer)
      ..add(AnswerPayload.serializer)
      ..add(AsyncOperation.serializer)
      ..add(AttemptResult.serializer)
      ..add(AttemptResultGradingStatusEnum.serializer)
      ..add(AttemptResultOutcomeEnum.serializer)
      ..add(AttemptResultRepairActionEnum.serializer)
      ..add(CandidateListResponse.serializer)
      ..add(CandidateResponse.serializer)
      ..add(CandidateResponseConfidenceBandEnum.serializer)
      ..add(CandidateStatus.serializer)
      ..add(CapabilityFlags.serializer)
      ..add(ConceptHistoryResponse.serializer)
      ..add(ConceptHistoryResponseStateBandEnum.serializer)
      ..add(ConceptProgressItem.serializer)
      ..add(ConceptProgressItemConfidenceBandEnum.serializer)
      ..add(ConceptProgressItemReviewWindowEnum.serializer)
      ..add(ConceptProgressItemStateBandEnum.serializer)
      ..add(ConsentAcceptanceRequest.serializer)
      ..add(ConsentAcceptanceResponse.serializer)
      ..add(ConsentDecision.serializer)
      ..add(ConsentResponse.serializer)
      ..add(ConsentStatus.serializer)
      ..add(ConsentType.serializer)
      ..add(CreateLearningUpdateRequest.serializer)
      ..add(DeclaredFile.serializer)
      ..add(DeletionProofSummary.serializer)
      ..add(DeletionStatus.serializer)
      ..add(DeviceRegistrationRequest.serializer)
      ..add(DeviceRegistrationRequestPlatformEnum.serializer)
      ..add(DeviceRegistrationResponse.serializer)
      ..add(DeviceRegistrationResponsePlatformEnum.serializer)
      ..add(DueReasonExplanation.serializer)
      ..add(DueReasonExplanationReasonCodeEnum.serializer)
      ..add(DueReasonExplanationTemplateKeyEnum.serializer)
      ..add(ErrorDetail.serializer)
      ..add(ErrorEnvelope.serializer)
      ..add(EvidenceSummary.serializer)
      ..add(EvidenceSummaryConfidenceBandEnum.serializer)
      ..add(FieldError.serializer)
      ..add(FinalizeUploadRequest.serializer)
      ..add(FirstMissionSummary.serializer)
      ..add(HealthResponse.serializer)
      ..add(HealthStatus.serializer)
      ..add(HomeMission.serializer)
      ..add(HomeMissionStatusEnum.serializer)
      ..add(HomeResponse.serializer)
      ..add(HomeResponseStateEnum.serializer)
      ..add(IdempotencyHeaders.serializer)
      ..add(InputType.serializer)
      ..add(KnowledgeCommitResponse.serializer)
      ..add(LearningPathPreviewConcept.serializer)
      ..add(LearningPathPreviewResponse.serializer)
      ..add(LearningUpdateListResponse.serializer)
      ..add(LearningUpdateResponse.serializer)
      ..add(LearningUpdateStatus.serializer)
      ..add(MediaReference.serializer)
      ..add(MediaReferenceMediaTypeEnum.serializer)
      ..add(MissionCompletionResult.serializer)
      ..add(MissionCompletionResultEngagementStatusEnum.serializer)
      ..add(MissionCompletionResultNextSuggestedActionEnum.serializer)
      ..add(MissionCompletionResultStatusEnum.serializer)
      ..add(MissionItemResponse.serializer)
      ..add(MissionItemResponseMissionTypeEnum.serializer)
      ..add(MissionItemResponseStatusEnum.serializer)
      ..add(MissionManifest.serializer)
      ..add(MissionManifestItem.serializer)
      ..add(MissionManifestItemMissionTypeEnum.serializer)
      ..add(MissionManifestItemQuestionTypeEnum.serializer)
      ..add(MissionManifestItemStatusEnum.serializer)
      ..add(MissionMediaLinks.serializer)
      ..add(MissionReefResult.serializer)
      ..add(MissionReefResultConditionEnum.serializer)
      ..add(MissionRewardGrant.serializer)
      ..add(MissionStreakResult.serializer)
      ..add(MissionStreakResultQualificationEnum.serializer)
      ..add(MissionSummary.serializer)
      ..add(MissionSummaryStatusEnum.serializer)
      ..add(MultipleChoiceAnswer.serializer)
      ..add(MultipleChoiceAnswerTypeEnum.serializer)
      ..add(NumericAnswer.serializer)
      ..add(NumericAnswerTypeEnum.serializer)
      ..add(PageConceptProgressItem.serializer)
      ..add(PageMeta.serializer)
      ..add(PageParams.serializer)
      ..add(PageQuestionReportSummary.serializer)
      ..add(PendingResourceSummary.serializer)
      ..add(PrivacyDeletionCancelRequest.serializer)
      ..add(PrivacyDeletionRequest.serializer)
      ..add(PrivacyDeletionResponse.serializer)
      ..add(PrivacyDeletionResponseStatusEnum.serializer)
      ..add(PrivacyExportRequest.serializer)
      ..add(PrivacyExportResponse.serializer)
      ..add(PrivacyExportResponseStatusEnum.serializer)
      ..add(ProfilePreferencesResponse.serializer)
      ..add(ProfilePreferencesResponseLockScreenDetailEnum.serializer)
      ..add(ProfilePreferencesUpdateRequest.serializer)
      ..add(ProfileResponse.serializer)
      ..add(ProfileSummary.serializer)
      ..add(ProfileUpdateRequest.serializer)
      ..add(ProgressStatisticsResponse.serializer)
      ..add(PublicQuestion.serializer)
      ..add(PublicQuestionOption.serializer)
      ..add(PublicQuestionQuestionTypeEnum.serializer)
      ..add(PublicResponseConfig.serializer)
      ..add(PublicResponseConfigTypeEnum.serializer)
      ..add(QuestionReportCreateRequest.serializer)
      ..add(QuestionReportCreateRequestReportTypeEnum.serializer)
      ..add(QuestionReportResponse.serializer)
      ..add(QuestionReportResponseEvidenceStateEnum.serializer)
      ..add(QuestionReportResponseReportTypeEnum.serializer)
      ..add(QuestionReportResponseStatusEnum.serializer)
      ..add(QuestionReportSummary.serializer)
      ..add(QuestionReportSummaryEvidenceStateEnum.serializer)
      ..add(QuestionReportSummaryReportTypeEnum.serializer)
      ..add(QuestionReportSummaryStatusEnum.serializer)
      ..add(ReefDetail.serializer)
      ..add(ReefDetailConditionEnum.serializer)
      ..add(ReefSummary.serializer)
      ..add(ReefSummaryConditionEnum.serializer)
      ..add(RequestHeaders.serializer)
      ..add(RequestHeadersXPlatformEnum.serializer)
      ..add(RetryLearningUpdateRequest.serializer)
      ..add(RetryLearningUpdateRequestStageEnum.serializer)
      ..add(RewardGrant.serializer)
      ..add(RewardGrantPermittedActionsEnum.serializer)
      ..add(RewardGrantPlacementStateEnum.serializer)
      ..add(RewardGrantRewardTypeEnum.serializer)
      ..add(RewardInventoryResponse.serializer)
      ..add(RewardPlacementRequest.serializer)
      ..add(SchedulingExplanation.serializer)
      ..add(SchedulingExplanationReasonCodesEnum.serializer)
      ..add(SchedulingExplanationTemplateKeyEnum.serializer)
      ..add(SchedulingExplanationTriggerEventTypeEnum.serializer)
      ..add(SeabedReef.serializer)
      ..add(SeabedReefConditionEnum.serializer)
      ..add(SeabedResponse.serializer)
      ..add(SessionBootstrapResponse.serializer)
      ..add(SessionRevocationScope.serializer)
      ..add(SessionRevokeRequest.serializer)
      ..add(ShortAnswerText.serializer)
      ..add(ShortAnswerTextTypeEnum.serializer)
      ..add(SingleChoiceAnswer.serializer)
      ..add(SingleChoiceAnswerTypeEnum.serializer)
      ..add(SourceUploadSummary.serializer)
      ..add(SubjectSummary.serializer)
      ..add(SubmitAttemptRequest.serializer)
      ..add(SubmitVerificationDecisionsRequest.serializer)
      ..add(SubmitVerificationDecisionsResponse.serializer)
      ..add(TodayMissionResponse.serializer)
      ..add(TodayMissionResponseStateEnum.serializer)
      ..add(UpdateLearningUpdateRequest.serializer)
      ..add(UploadGrantRequest.serializer)
      ..add(UploadGrantResponse.serializer)
      ..add(UploadGrantResponseMethodEnum.serializer)
      ..add(UploadStatus.serializer)
      ..add(Value.serializer)
      ..add(VerificationDecision.serializer)
      ..add(VerificationDecisionResult.serializer)
      ..add(VerificationDecisionValue.serializer)
      ..add(XpSeriesPoint.serializer)
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(CandidateResponse)]),
          () => ListBuilder<CandidateResponse>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(ConceptProgressItem)]),
          () => ListBuilder<ConceptProgressItem>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(ConsentStatus)]),
          () => ListBuilder<ConsentStatus>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(ConsentStatus)]),
          () => ListBuilder<ConsentStatus>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(PendingResourceSummary)]),
          () => ListBuilder<PendingResourceSummary>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(PendingResourceSummary)]),
          () => ListBuilder<PendingResourceSummary>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(SubjectSummary)]),
          () => ListBuilder<SubjectSummary>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(DeclaredFile)]),
          () => ListBuilder<DeclaredFile>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(DeletionProofSummary)]),
          () => ListBuilder<DeletionProofSummary>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(FieldError)]),
          () => ListBuilder<FieldError>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(LearningPathPreviewConcept)]),
          () => ListBuilder<LearningPathPreviewConcept>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(LearningUpdateResponse)]),
          () => ListBuilder<LearningUpdateResponse>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(MediaReference)]),
          () => ListBuilder<MediaReference>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(PublicQuestionOption)]),
          () => ListBuilder<PublicQuestionOption>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(MissionManifestItem)]),
          () => ListBuilder<MissionManifestItem>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(MissionRewardGrant)]),
          () => ListBuilder<MissionRewardGrant>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(QuestionReportSummary)]),
          () => ListBuilder<QuestionReportSummary>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(RewardGrant)]),
          () => ListBuilder<RewardGrant>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(RewardGrant)]),
          () => ListBuilder<RewardGrant>())
      ..addBuilderFactory(
          const FullType(BuiltList,
              const [const FullType(RewardGrantPermittedActionsEnum)]),
          () => ListBuilder<RewardGrantPermittedActionsEnum>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(SchedulingExplanation)]),
          () => ListBuilder<SchedulingExplanation>())
      ..addBuilderFactory(
          const FullType(BuiltList,
              const [const FullType(SchedulingExplanationReasonCodesEnum)]),
          () => ListBuilder<SchedulingExplanationReasonCodesEnum>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(SeabedReef)]),
          () => ListBuilder<SeabedReef>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(SourceUploadSummary)]),
          () => ListBuilder<SourceUploadSummary>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(String)]),
          () => ListBuilder<String>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(VerificationDecision)]),
          () => ListBuilder<VerificationDecision>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(VerificationDecisionResult)]),
          () => ListBuilder<VerificationDecisionResult>())
      ..addBuilderFactory(
          const FullType(BuiltList, const [const FullType(XpSeriesPoint)]),
          () => ListBuilder<XpSeriesPoint>())
      ..addBuilderFactory(
          const FullType(
              BuiltMap, const [const FullType(String), const FullType(String)]),
          () => MapBuilder<String, String>())
      ..addBuilderFactory(
          const FullType(
              BuiltMap, const [const FullType(String), const FullType(String)]),
          () => MapBuilder<String, String>())
      ..addBuilderFactory(
          const FullType(
              BuiltMap, const [const FullType(String), const FullType(int)]),
          () => MapBuilder<String, int>())
      ..addBuilderFactory(
          const FullType(
              BuiltMap, const [const FullType(String), const FullType(int)]),
          () => MapBuilder<String, int>())
      ..addBuilderFactory(
          const FullType(
              BuiltList, const [const FullType(LearningPathPreviewConcept)]),
          () => ListBuilder<LearningPathPreviewConcept>())
      ..addBuilderFactory(
          const FullType(BuiltMap, const [
            const FullType(String),
            const FullType.nullable(JsonObject)
          ]),
          () => MapBuilder<String, JsonObject?>())
      ..addBuilderFactory(
          const FullType(BuiltMap, const [
            const FullType(String),
            const FullType.nullable(JsonObject)
          ]),
          () => MapBuilder<String, JsonObject?>()))
    .build();

// ignore_for_file: deprecated_member_use_from_same_package,type=lint
