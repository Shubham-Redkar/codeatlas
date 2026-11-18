import type {
  RetrievedSourceResponse,
  ValidatedCitationResponse,
} from "./types/reasoning";

export interface CitationSourceMatch {
  citation: ValidatedCitationResponse;
  matchedSource: RetrievedSourceResponse | null;
  matchedSourceIndex: number; // 0-based index in sources array, or -1 if none
  isAmbiguous: boolean;
  explanation: string;
}

/**
 * Match a validated citation against retrieved source chunks without guessing based on ambiguous basenames.
 */
export function matchCitationToSource(
  citation: ValidatedCitationResponse,
  sources: RetrievedSourceResponse[]
): CitationSourceMatch {
  // If citation is unretrieved_file or malformed, it cannot match any retrieved source chunk
  if (citation.status === "unretrieved_file") {
    return {
      citation,
      matchedSource: null,
      matchedSourceIndex: -1,
      isAmbiguous: false,
      explanation: "File was not among the retrieved context sources supplied to the reasoning model.",
    };
  }

  if (citation.status === "malformed") {
    return {
      citation,
      matchedSource: null,
      matchedSourceIndex: -1,
      isAmbiguous: false,
      explanation: "Citation syntax is malformed (invalid line-range specification).",
    };
  }

  // Determine path to match: prefer matched_source_path from backend, fallback to file_path
  const targetPath = citation.matched_source_path || citation.file_path;

  // Filter sources matching the exact target path
  const sameFileSources: { source: RetrievedSourceResponse; index: number }[] = [];
  sources.forEach((s, idx) => {
    if (s.file_path === targetPath) {
      sameFileSources.push({ source: s, index: idx });
    }
  });

  if (sameFileSources.length === 0) {
    return {
      citation,
      matchedSource: null,
      matchedSourceIndex: -1,
      isAmbiguous: false,
      explanation: "No displayed retrieved source chunk matches this file path.",
    };
  }

  if (citation.status === "verified") {
    // If line numbers exist, look for exact bounding chunk
    if (citation.start_line !== null && citation.end_line !== null) {
      const lineMatching = sameFileSources.filter(
        ({ source }) =>
          source.start_line <= citation.start_line! &&
          citation.end_line! <= source.end_line
      );

      if (lineMatching.length === 1) {
        return {
          citation,
          matchedSource: lineMatching[0].source,
          matchedSourceIndex: lineMatching[0].index,
          isAmbiguous: false,
          explanation: `Verified within retrieved evidence chunk (lines ${lineMatching[0].source.start_line}–${lineMatching[0].source.end_line}).`,
        };
      }

      if (lineMatching.length > 1) {
        return {
          citation,
          matchedSource: lineMatching[0].source,
          matchedSourceIndex: lineMatching[0].index,
          isAmbiguous: true,
          explanation: `Multiple retrieved chunks contain lines ${citation.start_line}–${citation.end_line}. Highlighting first matching chunk.`,
        };
      }
    }

    if (sameFileSources.length === 1) {
      return {
        citation,
        matchedSource: sameFileSources[0].source,
        matchedSourceIndex: sameFileSources[0].index,
        isAmbiguous: false,
        explanation: `Verified against retrieved chunk in ${sameFileSources[0].source.file_path}.`,
      };
    }

    return {
      citation,
      matchedSource: sameFileSources[0].source,
      matchedSourceIndex: sameFileSources[0].index,
      isAmbiguous: true,
      explanation: "Multiple chunks retrieved for this file; exact chunk match is ambiguous.",
    };
  }

  if (citation.status === "out_of_bounds") {
    if (sameFileSources.length === 1) {
      const s = sameFileSources[0].source;
      return {
        citation,
        matchedSource: s,
        matchedSourceIndex: sameFileSources[0].index,
        isAmbiguous: false,
        explanation: `Referenced file retrieved (lines ${s.start_line}–${s.end_line}), but cited lines fall outside this window.`,
      };
    }

    return {
      citation,
      matchedSource: sameFileSources[0].source,
      matchedSourceIndex: sameFileSources[0].index,
      isAmbiguous: true,
      explanation: `Multiple chunks retrieved for this file, but cited lines fall outside their ranges.`,
    };
  }

  return {
    citation,
    matchedSource: null,
    matchedSourceIndex: -1,
    isAmbiguous: false,
    explanation: "No matching retrieved source found.",
  };
}
